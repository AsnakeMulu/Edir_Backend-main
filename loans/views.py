from decimal import Decimal
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.db import transaction as db_transaction
from api.models import EdirUser, TransactionChangeRequest, Transaction, Bank, Deposit
from .models import LoanConfig, Loan, LoanGuarantor, LoanCommitteeApproval
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser


def get_active_guarantee_count(edir_user_id):
    return LoanGuarantor.objects.filter(
        guarantor_id=edir_user_id,
        status='ACCEPTED',
        loan__status__in=['PENDING_COMMITTEE', 'APPROVED', 'ACTIVE']
    ).count()

def get_member_guarantee_metrics(edir_user_id, edir_id):
    active_guarantees = LoanGuarantor.objects.filter(
        guarantor_id=edir_user_id,
        loan__edir_id=edir_id,
        status='ACCEPTED',
        loan__status__in=['PENDING_COMMITTEE', 'APPROVED', 'ACTIVE']
    ).select_related('loan')

    count = active_guarantees.count()
    total_liability = Decimal('0.00')

    for g in active_guarantees:
        loan = g.loan
        total_guarantors = loan.guarantors.filter(status='ACCEPTED').count() or 1
        liability_portion = loan.remaining_balance / Decimal(total_guarantors)
        total_liability += liability_portion

    return count, total_liability

# ==========================================
# 1. LOAN CONFIGURATION (GET & PUT)
# ==========================================
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def loan_config_detail(request, edir_id):
    config, _ = LoanConfig.objects.get_or_create(edir_id=edir_id)

    if request.method == 'GET':
        return Response({
            'id': config.id,
            'edir': config.edir_id,
            'enabled': config.enabled,
            'interest_type': config.interest_type,
            'interest_value': str(config.interest_value),
            'min_amount': str(config.min_amount),
            'max_amount': str(config.max_amount),
            'min_guarantors': config.min_guarantors,
            'max_active_guarantees_per_member': config.max_active_guarantees_per_member,
            'max_guarantee_liability_per_member': str(config.max_guarantee_liability_per_member),
            'max_duration_months': config.max_duration_months,
            'requires_all_committee_approval': config.requires_all_committee_approval,
        }, status=status.HTTP_200_OK)

    elif request.method == 'PUT':
        is_committee = EdirUser.objects.filter(
            user=request.user, edir_id=edir_id, is_committee=True, status='Active'
        ).exists()
        if not is_committee:
            return Response({'error': 'Unauthorized: Only committee members can change configuration.'}, status=403)

        data = request.data
        try:
            config.enabled = data.get('enabled', config.enabled)
            config.interest_type = data.get('interest_type', config.interest_type)
            config.interest_value = Decimal(str(data.get('interest_value', config.interest_value)))
            config.min_amount = Decimal(str(data.get('min_amount', config.min_amount)))
            config.max_amount = Decimal(str(data.get('max_amount', config.max_amount)))
            config.min_guarantors = int(data.get('min_guarantors', config.min_guarantors))
            config.max_active_guarantees_per_member = int(data.get('max_active_guarantees_per_member', 3))
            config.max_guarantee_liability_per_member = Decimal(str(data.get('max_guarantee_liability_per_member', 20000.00)))
            config.max_duration_months = int(data.get('max_duration_months', config.max_duration_months))
            config.requires_all_committee_approval = data.get('requires_all_committee_approval', True)
            config.save()
            return Response({'message': 'Configuration updated successfully.'}, status=200)
        except Exception as e:
            return Response({'error': str(e)}, status=400)


# ==========================================
# 2. LOAN APPLICATION REQUEST (STAGE 1)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_loan(request, edir_id):
    # 1. Fetch Borrower EdirUser profile
    borrower_edir_user = EdirUser.objects.filter(
        user=request.user,
        edir_id=edir_id,
        status='Active'
    ).first()

    if not borrower_edir_user:
        return Response({'error': 'You are not an active member of this Edir.'}, status=status.HTTP_403_FORBIDDEN)

    config = get_object_or_404(LoanConfig, edir_id=edir_id)
    if not config.enabled:
        return Response({'error': 'Loans are disabled for this Edir.'}, status=status.HTTP_400_BAD_REQUEST)

    data = request.data
    try:
        amount = Decimal(str(data.get('amount', 0)))
        duration = int(data.get('duration_months', 6))
        # Expecting a list of EdirUser IDs (not CustomUser IDs)
        guarantor_ids = [int(gid) for gid in data.get('guarantor_ids', [])]
    except (ValueError, TypeError):
        return Response({'error': 'Invalid request parameters.'}, status=status.HTTP_400_BAD_REQUEST)

    # Validations
    if amount < config.min_amount or amount > config.max_amount:
        return Response(
            {'error': f'Loan amount must be between {config.min_amount} and {config.max_amount} ETB.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if len(guarantor_ids) < config.min_guarantors:
        return Response(
            {'error': f'A minimum of {config.min_guarantors} guarantors is required.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if borrower_edir_user.id in guarantor_ids:
        return Response({'error': 'You cannot select yourself as a guarantor.'}, status=status.HTTP_400_BAD_REQUEST)

    # Validate that all selected guarantors are active EdirUsers of THIS Edir
    valid_guarantors = EdirUser.objects.filter(
        id__in=guarantor_ids,
        edir_id=edir_id,
        status='Active'
    )

    if valid_guarantors.count() != len(guarantor_ids):
        return Response({'error': 'One or more selected guarantors are not active members of this Edir.'}, status=status.HTTP_400_BAD_REQUEST)

    # Check active guarantee limits per member
    for guarantor in valid_guarantors:
        active_count = get_active_guarantee_count(guarantor.id)
        if active_count >= config.max_active_guarantees_per_member:
            return Response(
                {'error': f'{guarantor.full_name} has reached the active guarantee limit ({config.max_active_guarantees_per_member}).'},
                status=status.HTTP_400_BAD_REQUEST
            )

    # Calculate Interest / Fee
    if config.interest_type == 'FLAT':
        interest = config.interest_value
    else:
        interest = (amount * config.interest_value) / Decimal('100.0')

    total_payable = amount + interest
    guaranteed_share = total_payable / Decimal(len(guarantor_ids))

    # Create Loan Record
    loan = Loan.objects.create(
        edir_id=edir_id,
        borrower=borrower_edir_user,
        principal_amount=amount,
        interest_amount=interest,
        total_payable=total_payable,
        duration_months=duration,
        status='PENDING_GUARANTORS'
    )

    # Create Guarantor entries
    for guarantor in valid_guarantors:
        LoanGuarantor.objects.create(
            loan=loan,
            guarantor=guarantor,
            guaranteed_amount=guaranteed_share,
            status='PENDING'
        )

    return Response({'message': 'Loan request created.', 'loan_id': loan.id}, status=status.HTTP_201_CREATED)


# ==========================================
# 3. LIST REQUESTS: FOR BORROWER
# ==========================================
# @api_view(['GET'])
# @permission_classes([IsAuthenticated])
# def my_loan_requests(request, edir_id):
#     current_edir_user = EdirUser.objects.filter(user=request.user, edir_id=edir_id).first()
#     if not current_edir_user:
#         return Response([], status=status.HTTP_200_OK)

#     loans = (
#         Loan.objects.filter(edir_id=edir_id, borrower=current_edir_user)
#         .prefetch_related('guarantors__guarantor', 'committee_approvals__committee_member')
#     )

#     data = []
#     for l in loans:
#         data.append({
#             'id': l.id,
#             'borrower_id': l.borrower_id,
#             'principal_amount': str(l.principal_amount),
#             'interest_amount': str(l.interest_amount),
#             'total_payable': str(l.total_payable),
#             'duration_months': l.duration_months,
#             'status': l.status,
#             'created_at': l.created_at.strftime('%Y-%m-%d %H:%M'),
#             'guarantors': [
#                 {
#                     'id': g.guarantor.id,
#                     'name': g.guarantor.full_name,
#                     'phone_number': g.guarantor.phone_number,
#                     'status': g.status,
#                     'guaranteed_amount': str(g.guaranteed_amount)
#                 } for g in l.guarantors.all()
#             ],
#             'committee_approvals': [
#                 {
#                     'id': c.committee_member.id,
#                     'name': c.committee_member.full_name,
#                     'phone_number': c.committee_member.phone_number,
#                     'status': c.status,
#                     'comment': c.comment,
#                     'decided_at': c.decided_at.strftime('%Y-%m-%d %H:%M') if c.decided_at else None,
#                 } for c in l.committee_approvals.all()
#             ]
#         })
#     return Response(data, status=status.HTTP_200_OK)


# # ==========================================
# # 4. LIST REQUESTS: FOR INVITED GUARANTOR
# # ==========================================
# @api_view(['GET'])
# @permission_classes([IsAuthenticated])
# def my_guarantee_requests(request, edir_id):
#     current_edir_user = EdirUser.objects.filter(
#         user=request.user, 
#         edir_id=edir_id, 
#         status='Active'
#     ).first()

#     if not current_edir_user:
#         return Response([], status=status.HTTP_200_OK)

#     combined_requests = []

#     # 1. Peer Guarantor Requests (exclude cancelled loans)
#     guarantor_invites = LoanGuarantor.objects.filter(
#         guarantor=current_edir_user,
#         loan__edir_id=edir_id
#     ).exclude(loan__status='CANCELLED').select_related('loan__borrower')

#     for inv in guarantor_invites:
#         combined_requests.append({
#             'request_type': 'GUARANTOR',
#             'loan_id': inv.loan.id,
#             'borrower_name': inv.loan.borrower.full_name,
#             'borrower_phone': inv.loan.borrower.phone_number,
#             'guaranteed_amount': str(inv.guaranteed_amount),
#             'total_payable': str(inv.loan.total_payable),
#             'status': inv.status,  # PENDING, ACCEPTED, DECLINED, REPLACEMENT_REQUESTED
#             'created_at': inv.loan.created_at.strftime('%Y-%m-%d %H:%M'),
#         })

#     # 2. Committee Consensus Tasks (exclude cancelled loans)
#     if current_edir_user.is_committee:
#         committee_tasks = (
#             LoanCommitteeApproval.objects.filter(
#                 committee_member=current_edir_user,
#                 loan__edir_id=edir_id
#             )
#             .exclude(loan__status__in=['CANCELLED', 'DRAFT'])
#             .select_related('loan__borrower')
#             .prefetch_related('loan__guarantors__guarantor')
#         )

#         for task in committee_tasks:
#             loan = task.loan
#             combined_requests.append({
#                 'request_type': 'COMMITTEE',
#                 'loan_id': loan.id,
#                 'borrower_name': loan.borrower.full_name,
#                 'borrower_phone': loan.borrower.phone_number,
#                 'principal_amount': str(loan.principal_amount),
#                 'interest_amount': str(loan.interest_amount),
#                 'total_payable': str(loan.total_payable),
#                 'duration_months': loan.duration_months,
#                 'status': task.status,  # Returns 'PENDING', 'APPROVED', or 'REJECTED' of THIS committee member
#                 'loan_status': loan.status,
#                 'decided_at': task.decided_at.strftime('%Y-%m-%d %H:%M') if task.decided_at else None,
#                 'comment': task.comment,
#                 'created_at': loan.created_at.strftime('%Y-%m-%d %H:%M'),
#                 'guarantors': [
#                     {
#                         'id': g.guarantor.id,
#                         'name': g.guarantor.full_name,
#                         'phone': g.guarantor.phone_number,
#                         'guaranteed_amount': str(g.guaranteed_amount),
#                         'status': g.status,
#                     } for g in loan.guarantors.all()
#                 ],
#             })

#     # Priority sorting: PENDING first, then ACCEPTED/APPROVED, then REJECTED/DECLINED
#     priority_map = {
#         'PENDING': 0,
#         'ACCEPTED': 1,
#         'APPROVED': 1,
#         'REPLACEMENT_REQUESTED': 2,
#         'DECLINED': 3,
#         'REJECTED': 3,
#     }
#     combined_requests.sort(key=lambda item: priority_map.get(item.get('status'), 99))

#     return Response(combined_requests, status=status.HTTP_200_OK)


# ==========================================
# 5. GUARANTOR ACTION: ACCEPT / DECLINE (STAGE 2)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def respond_guarantor(request, loan_id):
    decision = request.data.get('decision')
    if decision not in ['ACCEPTED', 'DECLINED']:
        return Response({'error': 'Decision must be ACCEPTED or DECLINED.'}, status=status.HTTP_400_BAD_REQUEST)

    loan = get_object_or_404(Loan, id=loan_id)

    # Find the EdirUser entry for the logged-in user in this specific Edir
    current_edir_user = EdirUser.objects.filter(user=request.user, edir=loan.edir, status='Active').first()
    if not current_edir_user:
        return Response({'error': 'You are not an active member of this Edir.'}, status=status.HTTP_403_FORBIDDEN)

    guarantor_entry = get_object_or_404(LoanGuarantor, loan=loan, guarantor=current_edir_user)

    if loan.status not in ['PENDING_GUARANTORS', 'GUARANTOR_REJECTED']:
        return Response({'error': 'Loan is not awaiting guarantor response.'}, status=status.HTTP_400_BAD_REQUEST)

    guarantor_entry.status = decision
    guarantor_entry.responded_at = timezone.now()
    guarantor_entry.save()

    # If any guarantor declines, set state so borrower can replace them
    if decision == 'DECLINED':
        loan.status = 'GUARANTOR_REJECTED'
        loan.save()
        return Response({'message': 'Declined. The applicant has been prompted to replace you.'}, status=status.HTTP_200_OK)

    # Check if ALL assigned guarantors have accepted
    all_guarantors = loan.guarantors.all()
    if all(g.status == 'ACCEPTED' for g in all_guarantors):
        loan.status = 'PENDING_COMMITTEE'
        loan.save()

        # Initialize committee consensus approval records using EdirUser records with is_committee=True
        committee_members = EdirUser.objects.filter(
            edir=loan.edir,
            is_committee=True,
            status='Active'
        )

        for cm in committee_members:
            LoanCommitteeApproval.objects.get_or_create(
                loan=loan,
                committee_member=cm,
                defaults={'status': 'PENDING'}
            )
        return Response({'message': 'All guarantors accepted. Sent to committee for review.'}, status=status.HTTP_200_OK)

    return Response({'message': 'Guarantor confirmation recorded.'}, status=status.HTTP_200_OK)


# ==========================================
# 3. GUARANTOR ASKS TO BE REPLACED
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_guarantor_replacement(request, loan_id):
    """Allows an accepted guarantor to ask the borrower to find a replacement."""
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.status in ['ACTIVE', 'COMPLETED', 'REJECTED']:
        return Response({'error': 'Cannot request replacement on an active or closed loan.'}, status=status.HTTP_400_BAD_REQUEST)

    current_edir_user = EdirUser.objects.filter(user=request.user, edir=loan.edir, status='Active').first()
    if not current_edir_user:
        return Response({'error': 'Active membership not found.'}, status=status.HTTP_403_FORBIDDEN)

    guarantor_entry = get_object_or_404(LoanGuarantor, loan=loan, guarantor=current_edir_user)
    guarantor_entry.status = 'REPLACEMENT_REQUESTED'
    guarantor_entry.save()

    # Revert loan status so borrower must replace before proceeding
    loan.status = 'GUARANTOR_REJECTED'
    loan.save()

    # Reset any committee approvals until new guarantor accepts
    loan.committee_approvals.all().delete()

    return Response({'message': 'Replacement requested. The borrower has been notified.'}, status=status.HTTP_200_OK)


# ==========================================
# 4. REPLACE GUARANTOR (ACCEPTS DECLINED, PENDING, OR REPLACEMENT_REQUESTED)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def replace_guarantor(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.borrower.user_id != request.user.id:
        return Response({'error': 'Only the borrower can replace guarantors.'}, status=status.HTTP_403_FORBIDDEN)

    old_edir_user_id = request.data.get('old_guarantor_id')
    new_edir_user_id = request.data.get('new_guarantor_id')

    if not old_edir_user_id or not new_edir_user_id:
        return Response({'error': 'Both old and new guarantor IDs are required.'}, status=status.HTTP_400_BAD_REQUEST)

    if int(new_edir_user_id) == loan.borrower_id:
        return Response({'error': 'You cannot guarantee your own loan.'}, status=status.HTTP_400_BAD_REQUEST)

    new_guarantor = EdirUser.objects.filter(id=new_edir_user_id, edir=loan.edir, status='Active').first()
    if not new_guarantor:
        return Response({'error': 'Selected member is not an active member of this Edir.'}, status=status.HTTP_400_BAD_REQUEST)

    if loan.guarantors.filter(guarantor=new_guarantor).exists():
        return Response({'error': 'This member is already assigned as a guarantor.'}, status=status.HTTP_400_BAD_REQUEST)

    config = LoanConfig.objects.filter(edir=loan.edir).first()
    if config:
        active_count = get_active_guarantee_count(new_guarantor.id)
        if active_count >= config.max_active_guarantees_per_member:
            return Response({'error': f'{new_guarantor.full_name} has reached the max guarantee quota.'}, status=status.HTTP_400_BAD_REQUEST)

    # Allow replacing if DECLINED, PENDING (unresponsive), or REPLACEMENT_REQUESTED
    target_entry = LoanGuarantor.objects.filter(
        loan=loan,
        guarantor_id=old_edir_user_id,
        status__in=['DECLINED', 'PENDING', 'REPLACEMENT_REQUESTED']
    ).first()

    if not target_entry:
        return Response({'error': 'Guarantor cannot be replaced or does not exist.'}, status=status.HTTP_400_BAD_REQUEST)

    total_count = loan.guarantors.count()
    share = loan.total_payable / Decimal(total_count)

    target_entry.delete()
    LoanGuarantor.objects.create(
        loan=loan,
        guarantor=new_guarantor,
        guaranteed_amount=share,
        status='PENDING'
    )

    loan.status = 'PENDING_GUARANTORS'
    loan.save()

    return Response({
        'message': f'Guarantor replaced successfully with {new_guarantor.full_name}.',
        'new_guarantor_name': new_guarantor.full_name
    }, status=status.HTTP_200_OK)

# ==========================================
# 7. COMMITTEE MULTI-SIGN CONSENSUS (STAGE 3)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def committee_decision(request, loan_id):
    decision = request.data.get('decision')
    comment = request.data.get('comment', '')

    if decision not in ['APPROVED', 'REJECTED']:
        return Response({'error': 'Decision must be APPROVED or REJECTED.'}, status=status.HTTP_400_BAD_REQUEST)

    loan = get_object_or_404(Loan, id=loan_id)

    # Fetch EdirUser profile with committee status
    committee_edir_user = EdirUser.objects.filter(
        user=request.user,
        edir=loan.edir,
        is_committee=True,
        status='Active'
    ).first()

    if not committee_edir_user:
        return Response({'error': 'You are not an active committee member of this Edir.'}, status=status.HTTP_403_FORBIDDEN)

    approval = get_object_or_404(
        LoanCommitteeApproval,
        loan=loan,
        committee_member=committee_edir_user
    )

    approval.status = decision
    approval.comment = comment
    approval.decided_at = timezone.now()
    approval.save()

    # Immediate rejection if any member denies
    if decision == 'REJECTED':
        loan.status = 'REJECTED'
        loan.save()
        return Response({'message': 'Loan rejected.'}, status=status.HTTP_200_OK)

    # Evaluate approval condition
    config = LoanConfig.objects.filter(edir=loan.edir).first()
    requires_consensus = config.requires_all_committee_approval if config else True

    all_approvals = loan.committee_approvals.all()
    if requires_consensus:
        if all(a.status == 'APPROVED' for a in all_approvals):
            loan.status = 'APPROVED'
            loan.save()
            return Response({'message': 'Unanimous approval reached. Loan approved.'}, status=status.HTTP_200_OK)
    else:
        approved_count = all_approvals.filter(status='APPROVED').count()
        if approved_count > (all_approvals.count() / 2):
            loan.status = 'APPROVED'
            loan.save()
            return Response({'message': 'Majority approval reached. Loan approved.'}, status=status.HTTP_200_OK)

    return Response({'message': 'Decision saved. Awaiting remaining committee members.'}, status=status.HTTP_200_OK)


# ==========================================
# 8. DETAILED LOAN AUDIT SCREEN
# ==========================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def loan_details(request, loan_id):
    loan = get_object_or_404(
        Loan.objects.prefetch_related('guarantors__guarantor', 'committee_approvals__committee_member'),
        id=loan_id
    )

    return Response({
        'id': loan.id,
        'edir_id': loan.edir_id,
        'borrower_id': loan.borrower.id,
        'borrower_name': loan.borrower.full_name,
        'borrower_phone': loan.borrower.phone_number,
        'principal_amount': str(loan.principal_amount),
        'interest_amount': str(loan.interest_amount),
        'total_payable': str(loan.total_payable),
        'duration_months': loan.duration_months,
        'status': loan.status,
        'guarantors': [
            {
                'id': g.guarantor.id,
                'name': g.guarantor.full_name,
                'phone_number': g.guarantor.phone_number,
                'status': g.status,
                'guaranteed_amount': str(g.guaranteed_amount)
            } for g in loan.guarantors.all()
        ],
        'committee_approvals': [
            {
                'id': c.committee_member.id,
                'name': c.committee_member.full_name,
                'status': c.status,
                'comment': c.comment
            } for c in loan.committee_approvals.all()
        ]
    }, status=status.HTTP_200_OK)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_eligible_guarantors(request, edir_id):
    search_query = request.GET.get('search', '').strip()
    raw_loan_id = request.GET.get('loan_id', None)

    members = EdirUser.objects.filter(edir_id=edir_id, status='Active').exclude(user=request.user)

    if raw_loan_id not in [None, '', 'null', 'undefined']:
        try:
            loan_id = int(raw_loan_id)
            existing_g_ids = LoanGuarantor.objects.filter(loan_id=loan_id).values_list('guarantor_id', flat=True)
            members = members.exclude(id__in=existing_g_ids)
        except (ValueError, TypeError):
            pass

    if search_query:
        members = members.filter(Q(full_name__icontains=search_query) | Q(phone_number__icontains=search_query))

    config = LoanConfig.objects.filter(edir_id=edir_id).first()
    max_count = config.max_active_guarantees_per_member if config else 3
    max_liability = config.max_guarantee_liability_per_member if config else Decimal('20000.00')

    eligible_list = []
    ineligible_list = []

    for m in members:
        count, liability = get_member_guarantee_metrics(m.id, edir_id)
        is_eligible = (count < max_count) and (liability < max_liability)

        item = {
            'id': m.id,
            'full_name': m.full_name,
            'phone_number': m.phone_number,
            'active_guarantees_count': count,
            'max_guarantees_allowed': max_count,
            'active_liability': str(liability),
            'max_liability_allowed': str(max_liability),
            'is_eligible': is_eligible,
        }

        if is_eligible:
            eligible_list.append(item)
        else:
            ineligible_list.append(item)

    # Eligible members first, disabled/ineligible at the very end
    final_list = eligible_list + ineligible_list
    return Response(final_list[:30], status=200)


# ==========================================
# 3. CANCEL LOAN REQUEST (ANY TIME BEFORE FULL COMMITTEE APPROVAL)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cancel_loan(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.borrower.user_id != request.user.id:
        return Response({'error': 'Unauthorized: Only the requester can cancel this application.'}, status=403)

    # Allowed until all committee members approve or money is disbursed
    if loan.status not in ['PENDING_GUARANTORS', 'GUARANTOR_REJECTED', 'PENDING_COMMITTEE']:
        return Response({'error': f'Cannot cancel loan that is already {loan.status}.'}, status=400)

    loan.status = 'CANCELLED'
    loan.save()

    # Cancel or clean up committee approvals
    loan.committee_approvals.all().delete()

    return Response({'message': 'Loan request has been cancelled successfully.'}, status=200)


# ==========================================
# 4. REMOVE PENDING GUARANTOR (IF OVER MINIMUM)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def remove_pending_guarantor(request, loan_id, guarantor_id):
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.borrower.user_id != request.user.id:
        return Response({'error': 'Unauthorized: Only the borrower can modify guarantors.'}, status=403)

    if loan.status not in ['PENDING_GUARANTORS', 'GUARANTOR_REJECTED']:
        return Response({'error': 'Cannot remove guarantors at this stage.'}, status=400)

    config = LoanConfig.objects.filter(edir_id=loan.edir_id).first()
    min_required = config.min_guarantors if config else 2

    # Verify that removing one leaves at least the minimum required
    current_count = loan.guarantors.count()
    if current_count <= min_required:
        return Response(
            {'error': f'Cannot remove guarantor. A minimum of {min_required} guarantors is required by policy.'},
            status=400
        )

    target_entry = LoanGuarantor.objects.filter(
        loan=loan,
        guarantor_id=guarantor_id,
        status__in=['PENDING', 'DECLINED', 'REPLACEMENT_REQUESTED']
    ).first()

    if not target_entry:
        return Response({'error': 'Only pending, declined, or replacement-requested guarantors can be removed.'}, status=400)

    target_entry.delete()

    # Recalculate liability share across remaining guarantors
    remaining_count = loan.guarantors.count()
    new_share = loan.total_payable / Decimal(remaining_count)
    loan.guarantors.all().update(guaranteed_amount=new_share)

    # If all remaining guarantors have accepted, move directly to committee
    all_remaining_accepted = loan.guarantors.filter(status='ACCEPTED').count() == remaining_count
    if all_remaining_accepted:
        loan.status = 'PENDING_COMMITTEE'
        loan.save()

        # Initialize committee members
        committee_members = EdirUser.objects.filter(edir=loan.edir, is_committee=True, status='Active')
        for cm in committee_members:
            LoanCommitteeApproval.objects.get_or_create(loan=loan, committee_member=cm, defaults={'status': 'PENDING'})

        return Response({'message': 'Guarantor removed. All remaining guarantors accepted; submitted to committee.'}, status=200)

    loan.status = 'PENDING_GUARANTORS'
    loan.save()
    return Response({'message': 'Pending guarantor removed and liabilities recalculated.'}, status=200)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_guarantor(request, loan_id):
    """
    Allows the borrower to invite an additional guarantor if not all guarantors have accepted yet.
    Recalculates liability share across all guarantors.
    """
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.borrower.user_id != request.user.id:
        return Response({'error': 'Unauthorized: Only the loan requester can add guarantors.'}, status=status.HTTP_403_FORBIDDEN)

    if loan.status not in ['PENDING_GUARANTORS', 'GUARANTOR_REJECTED']:
        return Response({'error': 'Cannot add guarantors once the loan has progressed to committee review or disbursement.'}, status=status.HTTP_400_BAD_REQUEST)

    new_edir_user_id = request.data.get('new_guarantor_id')
    if not new_edir_user_id:
        return Response({'error': 'Guarantor ID is required.'}, status=status.HTTP_400_BAD_REQUEST)

    if int(new_edir_user_id) == loan.borrower_id:
        return Response({'error': 'You cannot select yourself as a guarantor.'}, status=status.HTTP_400_BAD_REQUEST)

    new_guarantor = EdirUser.objects.filter(id=new_edir_user_id, edir=loan.edir, status='Active').first()
    if not new_guarantor:
        return Response({'error': 'Selected member is not an active member of this Edir.'}, status=status.HTTP_400_BAD_REQUEST)

    if loan.guarantors.filter(guarantor=new_guarantor).exists():
        return Response({'error': 'This member is already a guarantor on this loan.'}, status=status.HTTP_400_BAD_REQUEST)

    config = LoanConfig.objects.filter(edir=loan.edir).first()
    if config:
        active_count, active_liability = get_member_guarantee_metrics(new_guarantor.id, loan.edir_id)
        if active_count >= config.max_active_guarantees_per_member:
            return Response({'error': f'{new_guarantor.full_name} has reached the active guarantee limit ({config.max_active_guarantees_per_member}).'}, status=status.HTTP_400_BAD_REQUEST)
        if active_liability >= config.max_guarantee_liability_per_member:
            return Response({'error': f'{new_guarantor.full_name} has reached the max guarantee liability limit.'}, status=status.HTTP_400_BAD_REQUEST)

    # Calculate new share per guarantor
    total_count = loan.guarantors.count() + 1
    new_share = loan.total_payable / Decimal(total_count)

    # Create new guarantor entry
    LoanGuarantor.objects.create(
        loan=loan,
        guarantor=new_guarantor,
        guaranteed_amount=new_share,
        status='PENDING'
    )

    # Update existing guarantors' shares
    loan.guarantors.all().update(guaranteed_amount=new_share)

    loan.status = 'PENDING_GUARANTORS'
    loan.save()

    return Response({
        'message': f'{new_guarantor.full_name} added as guarantor. Notification sent.',
        'new_share': str(new_share)
    }, status=status.HTTP_201_CREATED)

# ==========================================
# 1. GET ACTIVE EDIR BANKS
# ==========================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_edir_banks(request, edir_id):
    banks = Bank.objects.filter(edir_id=edir_id, status='Active')
    data = [
        {
            'id': b.id,
            'bank_name': b.bank_name,
            'account_name': b.account_name,
            'account_number': b.account_number,
        }
        for b in banks
    ]
    return Response(data, status=status.HTTP_200_OK)


# ==========================================
# 2. SUBMIT LOAN REPAYMENT REQUEST (MAKER)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def submit_loan_payment(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)

    if loan.borrower.user_id != request.user.id:
        return Response({'error': 'Unauthorized: Only the borrower can submit repayments.'}, status=403)

    if loan.status not in ['ACTIVE', 'APPROVED']:
        return Response({'error': f'Cannot repay a loan in {loan.status} status.'}, status=400)

    try:
        amount = Decimal(str(request.data.get('amount', 0)))
        bank_id = int(request.data.get('bank_id'))
    except (ValueError, TypeError):
        return Response({'error': 'Invalid amount or bank selection.'}, status=400)

    if amount <= 0:
        return Response({'error': 'Payment amount must be greater than 0.'}, status=400)

    if amount > loan.remaining_balance:
        return Response(
            {'error': f'Amount cannot exceed remaining balance of {loan.remaining_balance} ETB.'},
            status=400
        )

    bank = get_object_or_404(Bank, id=bank_id, edir=loan.edir, status='Active')
    image_file = request.FILES.get('image', None)

    if not image_file:
        return Response({'error': 'Please attach proof of payment (screenshot / receipt).'}, status=400)

    # Create Maker-Checker change request
    change_request = TransactionChangeRequest.objects.create(
        edir=loan.edir,
        user=loan.borrower,
        maker=loan.borrower,
        action="CREATE",
        status="PENDING",
        image=image_file,
        new_value={
            "type": "LOAN_REPAYMENT",
            "loan_id": loan.id,
            "bank_id": bank.id,
            "bank_name": bank.bank_name,
            "account_name": bank.account_name,
            "account_number": bank.account_number,
            "amount": float(amount),
        }
    )

    return Response({
        'message': 'Payment request submitted successfully. Awaiting committee verification.',
        'request_id': change_request.id,
    }, status=status.HTTP_201_CREATED)


# ==========================================
# 3. APPROVE LOAN REPAYMENT (CHECKER)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def approve_loan_payment(request, request_id):
    change_request = get_object_or_404(TransactionChangeRequest, id=request_id)

    if change_request.status != "PENDING":
        return Response({'error': f'Request already {change_request.status}.'}, status=400)

    payload = change_request.new_value or {}
    if payload.get("type") != "LOAN_REPAYMENT":
        return Response({'error': 'Not a loan repayment request.'}, status=400)

    # Committee Verification Check
    checker_edir_user = EdirUser.objects.filter(
        user=request.user,
        edir=change_request.edir,
        is_committee=True,
        status='Active'
    ).first()

    if not checker_edir_user:
        return Response({'error': 'Unauthorized: Only active committee members can verify payments.'}, status=403)

    if checker_edir_user.id == change_request.maker_id:
        return Response({'error': 'Maker-Checker violation: You cannot verify your own payment.'}, status=400)

    loan_id = payload.get("loan_id")
    bank_id = payload.get("bank_id")
    payment_amount = Decimal(str(payload.get("amount", 0)))

    loan = get_object_or_404(Loan, id=loan_id)
    bank = get_object_or_404(Bank, id=bank_id)

    with db_transaction.atomic():
        # 1. Create Deposit Record
        deposit = Deposit.objects.create(
            transaction_type="PAYMENT",
            payment_method="TRANSFER",
            bank=bank,
            maker=change_request.maker,
            checker=checker_edir_user,
            image=change_request.image,
            payment_status="Paid"
        )

        # 2. Increase Bank Balance
        bank.amount += int(payment_amount)
        bank.save()

        # 3. Create Transaction Record
        trx = Transaction.objects.create(
            edir=loan.edir,
            transaction_type="PAYMENT",
            amount=int(payment_amount),
            payment_method="TRANSFER",
            deposit=deposit,
            user=change_request.user,
            payment_status="Paid"
        )

        # 4. Finalize Change Request
        change_request.status = "APPROVED"
        change_request.checker = checker_edir_user
        change_request.trx = trx
        change_request.approved_at = timezone.now()
        change_request.comment = request.data.get('comment', 'Approved by committee')
        change_request.save()

        # 5. Update Loan Balance & Complete if zero balance
        loan.paid_amount += payment_amount
        if loan.paid_amount >= loan.total_payable:
            loan.status = 'COMPLETED'
        elif loan.status == 'APPROVED':
            loan.status = 'ACTIVE'
        loan.save()

    return Response({
        'message': 'Payment approved. Deposit & Transaction recorded. Loan balance updated.',
        'remaining_balance': str(loan.remaining_balance),
        'remaining_principal': str(loan.remaining_principal),
        'remaining_fee': str(loan.remaining_fee),
    }, status=status.HTTP_200_OK)


# ==========================================
# 4. REJECT LOAN REPAYMENT (CHECKER)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reject_loan_payment(request, request_id):
    change_request = get_object_or_404(TransactionChangeRequest, id=request_id)

    if change_request.status != "PENDING":
        return Response({'error': f'Request already {change_request.status}.'}, status=400)

    checker_edir_user = EdirUser.objects.filter(
        user=request.user,
        edir=change_request.edir,
        is_committee=True,
        status='Active'
    ).first()

    if not checker_edir_user:
        return Response({'error': 'Unauthorized: Only committee members can reject requests.'}, status=403)

    change_request.status = "REJECTED"
    change_request.checker = checker_edir_user
    change_request.approved_at = timezone.now()
    change_request.comment = request.data.get('comment', 'Rejected payment receipt')
    change_request.save()

    return Response({'message': 'Payment request rejected.'}, status=status.HTTP_200_OK)


# ==========================================
# 5. UPDATED MY_LOAN_REQUESTS (INCLUDE BALANCES & PAYMENTS)
# ==========================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_loan_requests(request, edir_id):
    current_edir_user = EdirUser.objects.filter(user=request.user, edir_id=edir_id).first()
    if not current_edir_user:
        return Response([], status=status.HTTP_200_OK)

    loans = (
        Loan.objects.filter(edir_id=edir_id, borrower=current_edir_user)
        .prefetch_related('guarantors__guarantor', 'committee_approvals__committee_member')
    )

    data = []
    for l in loans:
        # Fetch payment requests for this loan
        payment_requests = TransactionChangeRequest.objects.filter(
            edir_id=edir_id,
            new_value__type="LOAN_REPAYMENT",
            new_value__loan_id=l.id
        ).order_by('-created_at')

        payments_data = [
            {
                'id': pr.id,
                'amount': str(pr.new_value.get('amount', 0)),
                'bank_name': pr.new_value.get('bank_name', ''),
                'status': pr.status,
                'comment': pr.comment,
                'image': pr.image.url if pr.image else None,
                'created_at': pr.created_at.strftime('%Y-%m-%d %H:%M'),
            }
            for pr in payment_requests
        ]

        data.append({
            'id': l.id,
            'borrower_id': l.borrower_id,
            'principal_amount': str(l.principal_amount),
            'interest_amount': str(l.interest_amount),
            'total_payable': str(l.total_payable),
            'paid_amount': str(l.paid_amount),
            'remaining_balance': str(l.remaining_balance),
            'remaining_principal': str(l.remaining_principal),
            'remaining_fee': str(l.remaining_fee),
            'monthly_installment': str(l.monthly_installment),
            'duration_months': l.duration_months,
            'status': l.status,
            'created_at': l.created_at.strftime('%Y-%m-%d %H:%M'),
            'guarantors': [
                {
                    'id': g.guarantor.id,
                    'name': g.guarantor.full_name,
                    'phone_number': g.guarantor.phone_number,
                    'status': g.status,
                    'guaranteed_amount': str(g.guaranteed_amount)
                } for g in l.guarantors.all()
            ],
            'committee_approvals': [
                {
                    'id': c.committee_member.id,
                    'name': c.committee_member.full_name,
                    'status': c.status,
                    'comment': c.comment,
                } for c in l.committee_approvals.all()
            ],
            'payments': payments_data
        })

    return Response(data, status=status.HTTP_200_OK)


# ==========================================
# 6. UPDATED MY_GUARANTEE_REQUESTS (INCLUDE PENDING PAYMENT APPROVALS)
# ==========================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_guarantee_requests(request, edir_id):
    current_edir_user = EdirUser.objects.filter(user=request.user, edir_id=edir_id, status='Active').first()
    if not current_edir_user:
        return Response([], status=status.HTTP_200_OK)

    combined_requests = []

    # 1. Peer Guarantor Requests
    guarantor_invites = LoanGuarantor.objects.filter(
        guarantor=current_edir_user,
        loan__edir_id=edir_id
    ).exclude(loan__status='CANCELLED').select_related('loan__borrower')

    for inv in guarantor_invites:
        combined_requests.append({
            'request_type': 'GUARANTOR',
            'loan_id': inv.loan.id,
            'borrower_name': inv.loan.borrower.full_name,
            'borrower_phone': inv.loan.borrower.phone_number,
            'guaranteed_amount': str(inv.guaranteed_amount),
            'total_payable': str(inv.loan.total_payable),
            'status': inv.status,
            'created_at': inv.loan.created_at.strftime('%Y-%m-%d %H:%M'),
        })

    # 2. Committee Initial Loan Consensus Tasks
    if current_edir_user.is_committee:
        committee_tasks = (
            LoanCommitteeApproval.objects.filter(committee_member=current_edir_user, loan__edir_id=edir_id)
            .exclude(loan__status__in=['CANCELLED', 'DRAFT'])
            .select_related('loan__borrower')
            .prefetch_related('loan__guarantors__guarantor')
        )

        for task in committee_tasks:
            loan = task.loan
            combined_requests.append({
                'request_type': 'COMMITTEE',
                'loan_id': loan.id,
                'borrower_name': loan.borrower.full_name,
                'borrower_phone': loan.borrower.phone_number,
                'principal_amount': str(loan.principal_amount),
                'interest_amount': str(loan.interest_amount),
                'total_payable': str(loan.total_payable),
                'duration_months': loan.duration_months,
                'status': task.status,
                'created_at': loan.created_at.strftime('%Y-%m-%d %H:%M'),
                'guarantors': [
                    {
                        'id': g.guarantor.id,
                        'name': g.guarantor.full_name,
                        'guaranteed_amount': str(g.guaranteed_amount),
                        'status': g.status,
                    } for g in loan.guarantors.all()
                ],
            })

        # 3. Committee Payment Approvals (Maker-Checker Queue)
        payment_requests = (
            TransactionChangeRequest.objects.filter(
                edir_id=edir_id,
                new_value__type="LOAN_REPAYMENT"
            )
            .exclude(maker=current_edir_user)  # Cannot verify own payments
            .select_related('user')
            .order_by('-created_at')
        )

        for pr in payment_requests:
            payload = pr.new_value or {}
            combined_requests.append({
                'request_type': 'PAYMENT_VERIFICATION',
                'payment_request_id': pr.id,
                'loan_id': payload.get('loan_id'),
                'borrower_name': pr.user.full_name if pr.user else 'Member',
                'borrower_phone': pr.user.phone_number if pr.user else '',
                'amount': str(payload.get('amount', 0)),
                'bank_name': payload.get('bank_name', ''),
                'account_number': payload.get('account_number', ''),
                'image': pr.image.url if pr.image else None,
                'status': pr.status,
                'comment': pr.comment,
                'created_at': pr.created_at.strftime('%Y-%m-%d %H:%M'),
            })

    priority_map = {
        'PENDING': 0,
        'ACCEPTED': 1,
        'APPROVED': 1,
        'REPLACEMENT_REQUESTED': 2,
        'DECLINED': 3,
        'REJECTED': 3,
    }
    combined_requests.sort(key=lambda item: priority_map.get(item.get('status'), 99))
    return Response(combined_requests, status=status.HTTP_200_OK)