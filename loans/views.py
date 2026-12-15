from decimal import Decimal
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.db import transaction as db_transaction
from api.models import EdirUser, TransactionChangeRequest, Transaction, Bank, Deposit, FeeAssignment, Fee, Edir
from .models import LoanConfig, Loan, LoanGuarantor, LoanCommitteeApproval, LoanConfigChangeRequest
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from django.forms.models import model_to_dict
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models.fields.files import FieldFile
from django.db.models import Model

import json
from django.db import transaction

PRIORITY_MAP = {
    'PENDING': 0,
    'PENDING_DISBURSEMENT': 0,
    'ACCEPTED': 1,
    'APPROVED': 2,
    'REPLACEMENT_REQUESTED': 3,
    'DECLINED': 4,
    'REJECTED': 4,
}

def model_to_json(instance, exclude=None):
    data = model_to_dict(instance, exclude=exclude or [])

    for field in instance._meta.fields:
        value = getattr(instance, field.name, None)

        # Handle File/Image fields
        if isinstance(value, FieldFile):
            if value and value.name:
                try:
                    data[field.name] = value.url
                except Exception:
                    data[field.name] = value.name
            else:
                data[field.name] = None

        # Handle ForeignKey / Model instances
        elif isinstance(value, Model):
            data[field.name] = value.pk

        # Handle datetime safely
        else:
            data[field.name] = value

    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))

def get_active_guarantee_count(edir_user_id):
    return LoanGuarantor.objects.filter(
        guarantor_id=edir_user_id,
        status='ACCEPTED',
        loan__status__in=['PENDING_COMMITTEE', 'APPROVED', 'ACTIVE']
    ).count()

# In loan/views.py:

def get_borrower_ongoing_debt(borrower_edir_user_id, edir_id):
    """
    Calculates total current debt for a borrower:
    1. Pending loans: requested principal_amount
    2. Active/Approved loans: Remaining Principal + Accrued Daily Interest to Date
       (Dynamically reduced whenever the member makes a repayment!)
    """
    ongoing_loans = Loan.objects.filter(
        edir_id=edir_id,
        borrower_id=borrower_edir_user_id,
        status__in=[
            'PENDING_GUARANTORS',
            'GUARANTOR_REJECTED',
            'PENDING_COMMITTEE',
            'PENDING_DISBURSEMENT',
            'APPROVED',
            'ACTIVE',
        ]
    )

    total_debt = Decimal('0.00')

    for loan in ongoing_loans:
        if loan.status in ['ACTIVE', 'APPROVED']:
            # Uses live financials: Remaining Principal + Accrued Interest to Date
            financials = loan.get_live_financials()
            total_debt += financials['total_due_today']
        else:
            # Pending loan: requested principal
            total_debt += loan.principal_amount

    return round(total_debt, 2)

def get_member_guarantee_metrics(edir_user_id, edir_id):
    """
    Calculates live liability exposure for a guarantor across:
    1. PENDING loans where guarantor clicked ACCEPTED: agreed liability share.
    2. ACTIVE loans: dynamically reduced remaining balance / accepted guarantors count.
    """
    guarantees = LoanGuarantor.objects.filter(
        guarantor_id=edir_user_id,
        loan__edir_id=edir_id,
        status='ACCEPTED',
        loan__status__in=[
            'PENDING_GUARANTORS',
            'GUARANTOR_REJECTED',
            'PENDING_COMMITTEE',
            'PENDING_DISBURSEMENT',
            'APPROVED',
            'ACTIVE',
        ]
    ).select_related('loan')

    count = guarantees.count()
    total_liability = Decimal('0.00')

    for g in guarantees:
        loan = g.loan
        if loan.status in ['ACTIVE', 'APPROVED']:
            total_accepted = loan.guarantors.filter(status='ACCEPTED').count() or 1
            # Automatically shrinks as the borrower repays down the balance!
            live_share = loan.remaining_balance / Decimal(total_accepted)
            total_liability += live_share
        else:
            total_liability += Decimal(str(g.guaranteed_amount or Decimal('0.00')))

    return count, round(total_liability, 2)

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
            'max_loans_per_borrower': config.max_loans_per_borrower,
            'max_ongoing_loan_amount_per_borrower': str(config.max_ongoing_loan_amount_per_borrower), # NEW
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
            config.max_loans_per_borrower = int(data.get('max_loans_per_borrower', 1))
            # Save new borrower debt ceiling
            config.max_ongoing_loan_amount_per_borrower = Decimal(
                str(data.get('max_ongoing_loan_amount_per_borrower', 50000.00))
            )
            config.max_active_guarantees_per_member = int(data.get('max_active_guarantees_per_member', 3))
            config.max_guarantee_liability_per_member = Decimal(str(data.get('max_guarantee_liability_per_member', 20000.00)))
            config.max_duration_months = int(data.get('max_duration_months', config.max_duration_months))
            config.requires_all_committee_approval = data.get('requires_all_committee_approval', True)
            config.save()
            return Response({'message': 'Configuration updated successfully.'}, status=200)
        except Exception as e:
            return Response({'error': str(e)}, status=400)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def create_loan_config_request(request, edir_id):

    is_committee = EdirUser.objects.filter(
        user=request.user,
        edir_id=edir_id,
        is_committee=True,
        status='Active'
    ).exists()

    if not is_committee:
        return Response(
            {'error': 'Only committee members can submit loan configuration requests.'},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        edir = Edir.objects.get(id=edir_id)     
        loan_config = LoanConfig.objects.filter(id=edir_id).first()
        # Prevent multiple pending requests
        pending_exists = LoanConfigChangeRequest.objects.filter(
            edir=edir,
            status='PENDING'
        ).exists()

        if pending_exists:
            return Response(
                {'error': 'A pending loan configuration request already exists.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        data = request.data

        allowed_fields = [
            'enabled',
            'interest_type',
            'interest_value',
            'min_amount',
            'max_amount',
            'min_guarantors',
            'max_loans_per_borrower',
            'max_ongoing_loan_amount_per_borrower',
            'max_active_guarantees_per_member',
            'max_guarantee_liability_per_member',
            'max_duration_months',
            'requires_all_committee_approval',
        ]

        new_value = {
            field: data[field]
            for field in allowed_fields
            if field in data
        }

        required_fields = [
            'enabled',
            'interest_type',
            'interest_value',
            'min_amount',
            'max_amount',
            'min_guarantors',
            'max_loans_per_borrower',
            'max_ongoing_loan_amount_per_borrower',
            'max_active_guarantees_per_member',
            'max_guarantee_liability_per_member',
            'max_duration_months',
            'requires_all_committee_approval',
        ]

        missing_fields = [
            field for field in required_fields
            if field not in new_value
        ]

        if missing_fields:
            return Response(
                {'error': f'Missing fields: {", ".join(missing_fields)}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if new_value['interest_type'] not in ['FLAT', 'PERCENTAGE']:
            return Response(
                {'error': 'Invalid interest type.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if Decimal(str(new_value['min_amount'])) > Decimal(str(new_value['max_amount'])):
            return Response(
                {'error': 'Minimum loan amount cannot exceed maximum loan amount.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # with transaction.atomic():

        #     # Recheck inside transaction to reduce duplicate submissions
        #     if LoanConfigChangeRequest.objects.filter(
        #         edir=edir,
        #         status='PENDING'
        #     ).exists():
        #         return Response(
        #             {'error': 'A pending request already exists.'},
        #             status=status.HTTP_400_BAD_REQUEST
        #         )
        maker = EdirUser.objects.filter(
                    user=request.user,
                    edir=edir,
                    status="Active"
                ).only("id").first()
        change_request = LoanConfigChangeRequest.objects.create(
            edir=edir,
            maker=maker,
            action="UPDATE",
            old_value= model_to_json(loan_config), 
            new_value=new_value,
            status='PENDING'
        )

        return Response({
            'message': 'Loan configuration request submitted successfully.',
            'request_id': change_request.id,
            'status': change_request.status
        }, status=status.HTTP_201_CREATED)

    except Edir.DoesNotExist:
        return Response(
            {'error': 'Edir not found.'},
            status=status.HTTP_404_NOT_FOUND
        )

    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_400_BAD_REQUEST
        )

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def review_loan_config_request(request, request_id):
    
    action = request.data.get('action')
    remarks = request.data.get('remarks', '')

    if action not in ['APPROVE', 'REJECT', 'CANCEL']:
        return Response(
            {'error': 'Invalid action.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        with transaction.atomic():

            change_request = (
                LoanConfigChangeRequest.objects
                .select_for_update()
                .select_related('edir', 'maker')
                .get(id=request_id)
            )

            # Only committee members can review
            is_committee = EdirUser.objects.filter(
                user=request.user,
                edir=change_request.edir,
                is_committee=True,
                status='Active'
            ).exists()

            if not is_committee:
                return Response(
                    {'error': 'Only committee members can review this request.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            checker = EdirUser.objects.filter(
                        user=request.user,
                        edir=change_request.edir,
                        status="Active"
                    ).only("id").first()
            # Maker cannot approve or reject own request
            if change_request.maker_id == request.user.id:
                return Response(
                    {'error': 'You cannot review your own request.'},
                    status=status.HTTP_403_FORBIDDEN
                )

            if change_request.status != 'PENDING':
                return Response(
                    {'error': 'This request has already been reviewed.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if action == 'APPROVE':

                config, _ = LoanConfig.objects.get_or_create(
                    edir=change_request.edir
                )

                new_value = change_request.new_value

                config.enabled = new_value['enabled']
                config.interest_type = new_value['interest_type']
                config.interest_value = Decimal(str(new_value['interest_value']))
                config.min_amount = Decimal(str(new_value['min_amount']))
                config.max_amount = Decimal(str(new_value['max_amount']))
                config.min_guarantors = int(new_value['min_guarantors'])

                config.max_loans_per_borrower = int(
                    new_value['max_loans_per_borrower']
                )

                config.max_ongoing_loan_amount_per_borrower = Decimal(
                    str(new_value['max_ongoing_loan_amount_per_borrower'])
                )

                config.max_active_guarantees_per_member = int(
                    new_value['max_active_guarantees_per_member']
                )

                config.max_guarantee_liability_per_member = Decimal(
                    str(new_value['max_guarantee_liability_per_member'])
                )

                config.max_duration_months = int(
                    new_value['max_duration_months']
                )

                config.requires_all_committee_approval = (
                    new_value['requires_all_committee_approval']
                )

                config.save()
                change_request.status = 'APPROVED'
            if action == "CANCEL":

                if change_request.maker_id != checker.id:
                    return Response(
                        {"error": "Only the maker can cancel this request."},
                        status=403
                    )

                change_request.status = "CANCELLED"
                # change.save()
            else:
                change_request.status = 'REJECTED'

            change_request.checker = checker
            change_request.remarks = remarks
            change_request.checked_at = timezone.now()

            change_request.save()

        return Response({
            'message': f'Loan configuration request {action.lower()}d successfully.',
            'status': change_request.status
        }, status=status.HTTP_200_OK)

    except LoanConfigChangeRequest.DoesNotExist:
        return Response(
            {'error': 'Loan configuration request not found.'},
            status=status.HTTP_404_NOT_FOUND
        )

    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_400_BAD_REQUEST
        )
    
# ==========================================
# 2. LOAN APPLICATION REQUEST (STAGE 1)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_loan(request, edir_id):
    borrower_edir_user = EdirUser.objects.filter(
        user=request.user, edir_id=edir_id, status='Active'
    ).first()

    if not borrower_edir_user:
        return Response({'error': 'You are not an active member of this Edir.'}, status=403)

    config = get_object_or_404(LoanConfig, edir_id=edir_id)
    if not config.enabled:
        return Response({'error': 'Loans are disabled for this Edir.'}, status=400)

    data = request.data
    try:
        amount = Decimal(str(data.get('amount', 0)))
        duration = int(data.get('duration_months', 6))
        guarantor_ids = [int(gid) for gid in data.get('guarantor_ids', [])]
    except (ValueError, TypeError):
        return Response({'error': 'Invalid request parameters.'}, status=400)

    if amount < config.min_amount or amount > config.max_amount:
        return Response({'error': f'Loan amount must be between {config.min_amount} and {config.max_amount} ETB.'}, status=400)
# In loan/views.py -> inside request_loan:

    raw_duration = request.data.get('duration_months')
    if raw_duration is None or str(raw_duration).strip() == '':
        return Response({'error': 'Tenure (duration in months) is required.'}, status=400)
    
    try:
        duration = int(raw_duration)
        if duration <= 0:
            return Response({'error': 'Tenure must be at least 1 month.'}, status=400)
        if config and duration > config.max_duration_months:
            return Response({'error': f'Tenure cannot exceed policy maximum of {config.max_duration_months} months.'}, status=400)
    except (ValueError, TypeError):
        return Response({'error': 'Invalid tenure value.'}, status=400)
    
    # --- 1. BORROWER LOAN COUNT CHECK ---
    ongoing_loans_count = Loan.objects.filter(
        edir_id=edir_id,
        borrower=borrower_edir_user,
        status__in=[
            'PENDING_GUARANTORS', 'GUARANTOR_REJECTED',
            'PENDING_COMMITTEE', 'PENDING_DISBURSEMENT',
            'APPROVED', 'ACTIVE'
        ]
    ).count()

    max_loans_count = getattr(config, 'max_loans_per_borrower', 1)
    if ongoing_loans_count >= max_loans_count:
        return Response({
            'error': f'Loan count limit reached: You have {ongoing_loans_count} ongoing loan(s) (pending or active). Policy limit is {max_loans_count}.'
        }, status=400)

    # In loan/views.py -> inside request_loan:

    # Check Borrower Total Ongoing Debt Ceiling
    current_debt = get_borrower_ongoing_debt(borrower_edir_user.id, edir_id)
    max_debt_ceiling = getattr(config, 'max_ongoing_loan_amount_per_borrower', Decimal('50000.00'))

    if (current_debt + amount) > max_debt_ceiling:
        available_limit = max(Decimal('0.00'), max_debt_ceiling - current_debt)
        return Response({
            'error': (
                f'Debt ceiling exceeded: Your current ongoing debt is {current_debt:,.2f} ETB '
                f'(includes pending requests, unpaid active principal, and accrued interest to date). '
                f'Requesting {amount:,.2f} ETB would bring total debt to {(current_debt + amount):,.2f} ETB, '
                f'exceeding the policy ceiling of {max_debt_ceiling:,.2f} ETB. '
                f'Maximum you can currently borrow is {available_limit:,.2f} ETB.'
            )
        }, status=400)

    if len(guarantor_ids) < config.min_guarantors:
        return Response({'error': f'A minimum of {config.min_guarantors} guarantors is required.'}, status=400)

    if borrower_edir_user.id in guarantor_ids:
        return Response({'error': 'You cannot select yourself as a guarantor.'}, status=400)

    valid_guarantors = EdirUser.objects.filter(id__in=guarantor_ids, edir_id=edir_id, status='Active')
    if valid_guarantors.count() != len(guarantor_ids):
        return Response({'error': 'One or more selected guarantors are not active members of this Edir.'}, status=400)

    # Calculate pro-rated interest & share
    if config.interest_type == 'FLAT':
        interest = config.interest_value
    else:
        annual_rate = config.interest_value
        interest = round(amount * (annual_rate / Decimal('100.0')) * (Decimal(duration) / Decimal('12.0')), 2)

    total_payable = amount + interest
    # guaranteed_share = round(total_payable / Decimal(len(guarantor_ids)), 2)
    guaranteed_share = round(amount / Decimal(len(guarantor_ids)), 2)

    # --- 3. GUARANTOR LIMITS CHECK (COUNT & DYNAMICALLY REDUCED LIABILITY) ---
    for g in valid_guarantors:
        count, liability = get_member_guarantee_metrics(g.id, edir_id)

        if count >= config.max_active_guarantees_per_member:
            return Response({
                'error': f'{g.full_name} has reached the limit of {config.max_active_guarantees_per_member} ongoing guaranteed loans.'
            }, status=400)

        # Verified against live liability (which shrank when previous borrowers made repayments)
        if (liability + guaranteed_share) > config.max_guarantee_liability_per_member:
            return Response({
                'error': f'{g.full_name} will exceed the maximum liability limit ({config.max_guarantee_liability_per_member} ETB). Current committed liability: {liability} ETB, Proposed: {guaranteed_share} ETB.'
            }, status=400)
        
    loan = Loan.objects.create(
        edir_id=edir_id,
        borrower=borrower_edir_user,
        principal_amount=amount,
        interest_amount=interest,
        total_payable=total_payable, 
        duration_months=duration,
        status='PENDING_GUARANTORS'
    )

    for g in valid_guarantors:
        LoanGuarantor.objects.create(
            loan=loan,
            guarantor=g,
            guaranteed_amount=guaranteed_share,
            status='PENDING'
        )

    return Response({'message': 'Loan request created.', 'loan_id': loan.id}, status=201)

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
    # share = loan.total_payable / Decimal(total_count)
    share = round(loan.principal_amount / Decimal(total_count), 2) 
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

    approval = get_object_or_404(
        LoanCommitteeApproval, 
        loan_id=loan_id, 
        committee_member__user=request.user
    )

    approval.status = decision
    approval.comment = comment
    approval.decided_at = timezone.now()
    approval.save()

    loan = approval.loan

    if decision == 'REJECTED':
        loan.status = 'REJECTED'
        loan.save()
        return Response({'message': 'Loan rejected.'}, status=200)

    # Check if all committee members approved
    all_approvals = loan.committee_approvals.all()
    if all(a.status == 'APPROVED' for a in all_approvals):
        # Move to PENDING_DISBURSEMENT instead of ACTIVE
        loan.status = 'PENDING_DISBURSEMENT'
        loan.save()
        return Response({'message': 'All committee members approved. Loan is ready for disbursement.'}, status=200)

    return Response({'message': 'Approval saved. Awaiting remaining committee members.'}, status=200)


# ==========================================
# 8. DETAILED LOAN AUDIT SCREEN
# ==========================================
# In loan/views.py -> replace loan_details:

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def loan_details(request, loan_id):
    loan = get_object_or_404(
        Loan.objects.select_related('borrower', 'edir').prefetch_related(
            'guarantors__guarantor', 'committee_approvals__committee_member'
        ),
        id=loan_id
    )

    current_edir_user = EdirUser.objects.filter(
        user=request.user, edir=loan.edir, status='Active'
    ).first()

    if not current_edir_user:
        return Response({'error': 'Unauthorized: Not an active member of this Edir.'}, status=403)

    is_borrower = (loan.borrower_id == current_edir_user.id)
    is_guarantor = loan.guarantors.filter(guarantor=current_edir_user).exists()
    is_committee = current_edir_user.is_committee

    # Allow borrower, guarantors, or any committee member of this Edir
    if not (is_borrower or is_guarantor or is_committee):
        return Response({'error': 'Unauthorized: You do not have permission to view this loan.'}, status=403)

    fin = loan.get_live_financials()

    payment_requests = TransactionChangeRequest.objects.filter(
        edir_id=loan.edir_id,
        new_value__type="LOAN_REPAYMENT",
        new_value__loan_id=loan.id
    ).order_by('-created_at')

    # In loan/views.py -> inside loan_details:

    payments_data = []
    for pr in payment_requests:
        payload = pr.new_value or {}
        fees_list = payload.get('fees', [])
        fee_amount = fees_list[0].get('amount') if (isinstance(fees_list, list) and len(fees_list) > 0 and isinstance(fees_list[0], dict)) else None

        # ✅ Read total_amount first, then fees[0].amount, then amount, then trx.amount
        amount_val = str(
            payload.get('total_amount') or 
            fee_amount or 
            payload.get('amount') or 
            (pr.trx.amount if pr.trx else 0)
        )

        payments_data.append({
            'id': pr.id,
            'amount': amount_val,                                         # ✅ Accurate payment amount
            'total_amount': amount_val,
            'bank_name': payload.get('bank_name', ''),
            'borrower_name': loan.borrower.full_name,
            'borrower_phone': loan.borrower.phone_number,
            'status': pr.status,
            'image': request.build_absolute_uri(pr.image.url) if pr.image else None,
            'created_at': pr.created_at.strftime('%Y-%m-%d %H:%M'),
        })

    return Response({
        'id': loan.id,
        'borrower_id': loan.borrower_id,
        'borrower_user_id': loan.borrower.user_id,
        'borrower_name': loan.borrower.full_name,
        'borrower_phone': loan.borrower.phone_number,
        'initial_principal': str(fin['initial_principal']),
        'remaining_principal': str(fin['remaining_principal']),
        'total_repaid': str(fin['total_repaid']),
        'total_principal_paid': str(fin['total_principal_paid']),
        'total_interest_paid': str(fin['total_interest_paid']),
        'accrued_interest_to_date': str(fin['accrued_interest_to_date']),
        'total_due_today': str(fin['total_due_today']),
        'days_elapsed': fin['days_elapsed'],
        'annual_rate': str(fin['annual_rate']),
        'duration_months': loan.duration_months,
        'status': loan.status,
        'disbursed_at': loan.disbursed_at.strftime('%Y-%m-%d') if loan.disbursed_at else None,
        'created_at': loan.created_at.strftime('%Y-%m-%d %H:%M'),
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
                'comment': c.comment,
            } for c in loan.committee_approvals.all()
        ],
        'payments': payments_data
    }, status=200)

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
        # Evaluates both pending accepted guarantees and active loans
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

    return Response((eligible_list + ineligible_list)[:30], status=200)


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
    # new_share = loan.total_payable / Decimal(total_count)
    new_share = round(loan.principal_amount / Decimal(total_count), 2) 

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
            {'error': f'Amount cannot exceed remaining balance of {loan.remaining_balance:,.2f} ETB.'},
            status=400
        )

    bank = get_object_or_404(Bank, id=bank_id, edir=loan.edir, status='Active')
    image_file = request.FILES.get('image', None)

    if not image_file:
        return Response({'error': 'Please attach proof of payment (screenshot / receipt).'}, status=400)

    # 1. Determine fee_id and assignment_id
    fee_id = str(loan.fee.id) if loan.fee else str(loan.id)
    
    # Lookup existing FeeAssignment for this loan's fee if already created at disbursement
    fa = None
    if loan.fee:
        fa = FeeAssignment.objects.filter(fee=loan.fee, user=loan.borrower).first()
    assignment_id = str(fa.id) if fa else fee_id

    # 2. Extract image file name
    image_name = image_file.name if image_file else ""

    # 3. Build structured new_value exactly as specified
    new_value_data = {
        "fees": [
            {
                "assignment_id": str(assignment_id),
                "fee_id": str(fee_id),
                "amount": float(amount),
                "penalty": 0,
                "penalty_days": 0,
                "days_late": 0,
                "increment_count": 0,
                "total_amount": float(amount),
            }
        ],
        "bank":  bank.id,
        "bank_name": bank.bank_name,
        "account_name": bank.account_name,
        "account_number": bank.account_number,
        "amount": float(amount),
        "total_amount": str(amount),
        "method": "TRANSFER",
        "type": "LOAN_REPAYMENT",
        "loan_id": loan.id,
        "bank_id": str(bank.id),
        "image_name": image_name,
    }

    # 4. Create TransactionChangeRequest
    change_request = TransactionChangeRequest.objects.create(
        edir=loan.edir,
        user=loan.borrower,
        maker=loan.borrower,
        action="CREATE",
        status="PENDING",
        image=image_file,
        new_value=new_value_data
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
        return Response({'error': f'Request already {change_request.status}.'}, status=status.HTTP_400_BAD_REQUEST)

    payload = change_request.new_value or {}
    if payload.get("type") != "LOAN_REPAYMENT":
        return Response({'error': 'Not a loan repayment request.'}, status=status.HTTP_400_BAD_REQUEST)

    # 1. Committee verification check
    checker_edir_user = EdirUser.objects.filter(
        user=request.user, edir=change_request.edir, is_committee=True, status='Active'
    ).first()

    if not checker_edir_user or checker_edir_user.id == change_request.maker_id:
        return Response({'error': 'Unauthorized or Maker-Checker violation.'}, status=status.HTTP_403_FORBIDDEN)

    # 2. Extract bank_id (handles new flat structure & fallback to dict/string)
    bank_val = payload.get("bank")
    if isinstance(bank_val, dict):
        bank_id = bank_val.get("id")
    else:
        bank_id = payload.get("bank_id") or bank_val

    # 3. Extract amount (from total_amount, fees[0].amount, or amount)
    payment_amount = Decimal(str(
        payload.get("total_amount") or 
        (payload.get("fees", [{}])[0].get("amount") if payload.get("fees") else 0) or
        payload.get("amount", 0)
    ))

    loan_id = payload.get("loan_id")
    loan = get_object_or_404(Loan, id=loan_id)
    bank = get_object_or_404(Bank, id=bank_id)

    financials = loan.get_live_financials(as_of=timezone.now())
    accrued_interest = financials['accrued_interest_to_date']

    with db_transaction.atomic():
        # Settle interest first, then principal
        if payment_amount >= accrued_interest:
            interest_portion = accrued_interest
            principal_portion = payment_amount - accrued_interest
        else:
            interest_portion = payment_amount
            principal_portion = Decimal('0.00')

        # 1. Create Deposit
        deposit = Deposit.objects.create(
            transaction_type="PAYMENT",
            payment_method="TRANSFER",
            bank=bank,
            maker=change_request.maker,
            checker=checker_edir_user,
            image=change_request.image,
            payment_status="Paid"
        )

        # 2. Update Bank Balance
        bank.amount += int(payment_amount)
        bank.save()

        # 3. Create Transaction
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
        change_request.save()

        # 5. Execute FeeAssignment
        if loan.fee:
            FeeAssignment.objects.create(
                fee=loan.fee,
                user=loan.borrower,
                transaction=trx
            )

        # 6. Update Loan Balances
        loan.paid_interest += interest_portion
        loan.paid_principal += principal_portion
        loan.paid_amount += payment_amount
        loan.last_interest_date = timezone.now()

        if loan.paid_principal >= loan.principal_amount:
            loan.status = 'COMPLETED'
        loan.save()

        # 7. Dynamically reduce accepted guarantors' liability
        accepted_guarantors = loan.guarantors.filter(status='ACCEPTED')
        if accepted_guarantors.exists():
            new_reduced_share = round(
                max(Decimal('0.00'), loan.principal_amount - loan.paid_principal) / Decimal(accepted_guarantors.count()), 
                2
            )
            accepted_guarantors.update(guaranteed_amount=new_reduced_share)

    return Response({
        'message': f'Payment approved: {interest_portion:,.2f} ETB to interest, {principal_portion:,.2f} ETB to principal.',
        'financials': loan.get_live_financials()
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
        return Response([], status=200)

    loans = Loan.objects.filter(edir_id=edir_id, borrower=current_edir_user).prefetch_related(
        'guarantors__guarantor', 'committee_approvals__committee_member'
    )

    data = []
    # In loan/views.py -> inside my_loan_requests:

    for l in loans:
        fin = l.get_live_financials()

        payment_requests = TransactionChangeRequest.objects.filter(
            edir_id=edir_id,
            new_value__type="LOAN_REPAYMENT",
            new_value__loan_id=l.id
        ).order_by('-created_at')

        payments_data = []
        for pr in payment_requests:
            payload = pr.new_value or {}
            fees_list = payload.get('fees', [])
            fee_amount = fees_list[0].get('amount') if (isinstance(fees_list, list) and len(fees_list) > 0 and isinstance(fees_list[0], dict)) else None

            # ✅ Read total_amount first, then fees[0].amount, then amount, then trx.amount
            amount_val = str(
                payload.get('total_amount') or 
                fee_amount or 
                payload.get('amount') or 
                (pr.trx.amount if pr.trx else 0)
            )

            payments_data.append({
                'id': pr.id,
                'amount': amount_val,                                         # ✅ Accurate payment amount
                'total_amount': amount_val,
                'bank_name': payload.get('bank_name', ''),
                'borrower_name': l.borrower.full_name,
                'borrower_phone': l.borrower.phone_number,
                'status': pr.status,
                'image': request.build_absolute_uri(pr.image.url) if pr.image else None,
                'created_at': pr.created_at.strftime('%Y-%m-%d %H:%M'),
            })

        data.append({
            'id': l.id,
            'borrower_id': l.borrower_id,
            'borrower_user_id': l.borrower.user_id,
            'borrower_name': l.borrower.full_name,       # <--- ADD THIS
            'borrower_phone': l.borrower.phone_number, 
            'initial_principal': str(fin['initial_principal']),
            'remaining_principal': str(fin['remaining_principal']),
            'total_repaid': str(fin['total_repaid']),
            'total_principal_paid': str(fin['total_principal_paid']),
            'total_interest_paid': str(fin['total_interest_paid']),
            'accrued_interest_to_date': str(fin['accrued_interest_to_date']),
            'total_due_today': str(fin['total_due_today']),
            'days_elapsed': fin['days_elapsed'],
            'annual_rate': str(fin['annual_rate']),
            'duration_months': l.duration_months,
            'status': l.status,
            'disbursed_at': l.disbursed_at.strftime('%Y-%m-%d') if l.disbursed_at else None,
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

    return Response(data, status=200)

# ==========================================
# 6. UPDATED MY_GUARANTEE_REQUESTS (INCLUDE PENDING PAYMENT APPROVALS)
# ==========================================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_guarantee_requests(request, edir_id):
    current_edir_user = EdirUser.objects.filter(
        user=request.user, 
        edir_id=edir_id, 
        status='Active'
    ).first()

    if not current_edir_user:
        return Response([], status=status.HTTP_200_OK)

    combined_requests = []

    # 1. Peer Guarantor Requests
    guarantor_invites = LoanGuarantor.objects.filter(
        guarantor=current_edir_user,
        loan__edir_id=edir_id
    ).exclude(loan__status='CANCELLED').select_related('loan__borrower')

    for inv in guarantor_invites:
        loan = inv.loan
        total_guarantors_count = loan.guarantors.count() or 1
        accepted_guarantors_count = loan.guarantors.filter(status='ACCEPTED').count() or 1
        principal_share = round(loan.principal_amount / Decimal(total_guarantors_count), 2)

        if loan.status == 'COMPLETED':
            live_liability = Decimal('0.00')
        elif loan.status in ['ACTIVE', 'APPROVED'] and loan.disbursed_at:
            live_liability = round(loan.remaining_balance / Decimal(accepted_guarantors_count), 2)
        else:
            live_liability = principal_share

        combined_requests.append({
            'request_type': 'GUARANTOR',
            'id': loan.id,
            'loan_id': loan.id,
            'borrower_name': loan.borrower.full_name,
            'borrower_phone': loan.borrower.phone_number,
            'guaranteed_amount': str(principal_share),
            'principal_amount': str(loan.principal_amount),
            'principal_share': str(principal_share),
            'current_liability': str(live_liability),
            'total_payable': str(loan.total_payable),
            'loan_status': loan.status,
            'status': inv.status,
            'created_at': loan.created_at.strftime('%Y-%m-%d %H:%M'),
        })

    # 2. Committee Consensus & Disbursement Tasks
    if current_edir_user.is_committee:
        config = LoanConfig.objects.filter(edir_id=edir_id).first()
        annual_rate_str = str(config.interest_value if config else 20)

        committee_tasks = (
            LoanCommitteeApproval.objects.filter(
                committee_member=current_edir_user,
                loan__edir_id=edir_id
            )
            .exclude(loan__status__in=['CANCELLED', 'DRAFT'])
            .select_related('loan__borrower')
            .prefetch_related('loan__guarantors__guarantor')
        )

        for task in committee_tasks:
            loan = task.loan
            is_disbursement_pending = (loan.status == 'PENDING_DISBURSEMENT')
            total_g_count = loan.guarantors.count() or 1
            pure_principal_share = round(loan.principal_amount / Decimal(total_g_count), 2)

            combined_requests.append({
                'request_type': 'COMMITTEE',
                'id': loan.id,
                'loan_id': loan.id,
                'borrower_id': loan.borrower.id,
                'borrower_user_id': loan.borrower.user_id,
                'borrower_name': loan.borrower.full_name,
                'borrower_phone': loan.borrower.phone_number,
                'principal_amount': str(loan.principal_amount),
                'annual_rate': annual_rate_str,
                'interest_amount': str(loan.interest_amount),
                'total_payable': str(loan.total_payable),
                'duration_months': loan.duration_months,
                'status': 'PENDING_DISBURSEMENT' if is_disbursement_pending else task.status,
                'vote_status': task.status,
                'loan_status': loan.status,
                'is_self_loan': (loan.borrower.user_id == request.user.id),
                'decided_at': task.decided_at.strftime('%Y-%m-%d %H:%M') if task.decided_at else None,
                'comment': task.comment,
                'created_at': loan.created_at.strftime('%Y-%m-%d %H:%M'),
                'guarantors': [
                    {
                        'id': g.guarantor.id,
                        'name': g.guarantor.full_name,
                        'phone': g.guarantor.phone_number,
                        'guaranteed_amount': str(pure_principal_share),
                        'status': g.status,
                    } for g in loan.guarantors.all()
                ],
            })

        # 3. Committee Verification Queue (Repayments & Disbursements)
        verification_requests = (
            TransactionChangeRequest.objects.filter(
                edir_id=edir_id,
                new_value__type__in=["LOAN_REPAYMENT", "LOAN_DISBURSEMENT"]
            )
            .select_related('user', 'maker')
            .order_by('-created_at')
        )

        for pr in verification_requests:
            payload = pr.new_value or {}
            req_type_code = payload.get("type", "LOAN_REPAYMENT")
            is_self = (pr.maker_id == current_edir_user.id)

            borrower_user = pr.user or pr.maker
            b_name = borrower_user.full_name if borrower_user else payload.get('borrower_name', 'Member')
            b_phone = borrower_user.phone_number if borrower_user else payload.get('borrower_phone', '')
            maker_name = pr.maker.full_name if pr.maker else 'Committee Member'

            # ✅ Read flat bank structure (with fallback to dict if old records exist)
            bank_obj = payload.get("bank")
            if isinstance(bank_obj, dict):
                b_name_bank = bank_obj.get("name", "")
                acc_num = bank_obj.get("account_number", "")
                acc_name = bank_obj.get("account_name", "")
            else:
                b_name_bank = payload.get("bank_name", "")
                acc_num = payload.get("account_number", "")
                acc_name = payload.get("account_name", "")

            amount_val = str(
                payload.get("total_amount") or 
                (payload.get("fees", [{}])[0].get("amount") if payload.get("fees") else 0) or
                payload.get("amount", 0)
            )

            image_url = None
            if pr.image:
                try:
                    image_url = request.build_absolute_uri(pr.image.url)
                except Exception:
                    image_url = None

            combined_requests.append({
                'request_type': 'TRANSACTION_VERIFICATION',
                'type': req_type_code,
                'payment_request_id': pr.id,
                'loan_id': payload.get('loan_id'),
                'borrower_name': b_name,
                'borrower_phone': b_phone,
                'maker_name': maker_name,
                'amount': amount_val,
                'bank_name': b_name_bank,
                'account_name': acc_name,
                'account_number': acc_num,
                'image': image_url,
                'status': pr.status,
                'comment': pr.comment,
                'is_self_submission': is_self,
                'created_at': pr.created_at.strftime('%Y-%m-%d %H:%M'),
            })

    combined_requests.sort(key=lambda item: PRIORITY_MAP.get(item.get('status'), 99))
    return Response(combined_requests, status=status.HTTP_200_OK)

# ==========================================
# 2. CONFIRM & DISBURSE LOAN (EXECUTES Fee.objects.create)
# ==========================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def disburse_loan(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)

    # Committee permission check
    committee_user = EdirUser.objects.filter(
        user=request.user, 
        edir=loan.edir, 
        is_committee=True, 
        status='Active'
    ).first()

    if not committee_user:
            return Response({'error': 'Unauthorized: Only committee members can disburse loans.'}, status=403)
    if committee_user.id == loan.borrower_id or loan.borrower.user_id == request.user.id:
            return Response({'error': 'Maker-Checker violation: You cannot disburse your own loan.'}, status=400)

        # if loan.status != 'PENDING_DISBURSEMENT':
        #     return Response({'error': f'Cannot disburse a loan in {loan.status} status.'}, status=400)
    if loan.status != 'PENDING_DISBURSEMENT':
        return Response({'error': f'Cannot disburse a loan in {loan.status} status.'}, status=400)

    payment_date = request.data.get('payment_date', timezone.now().date())
    name = request.data.get('name', f"Loan #{loan.id} - {loan.borrower.full_name}")
    reason = request.data.get('reason', f"Loan Disbursement for {loan.borrower.full_name}")
    amount = loan.principal_amount

    with db_transaction.atomic():
        # Get or create 'Loan' category for this Edir
        # category, _ = Category.objects.get_or_create(
        #     name="Loan",
        #     edir=loan.edir,
        #     defaults={"status": "Active"}
        # )

        # Execute Fee.objects.create
        expense = Fee.objects.create(
            edir=loan.edir,
            category="Loan",
            supported_member=loan.borrower,
            payment_date=payment_date,
            name=name,
            reason=reason,
            amount=amount,
            status="Active",
            fee_type="Expense",
        )

        # Update loan record: set fee, change status to ACTIVE, start interest clock
        loan.fee = expense
        loan.status = 'ACTIVE'
        loan.disbursed_at = timezone.now()
        loan.last_interest_date = timezone.now()
        loan.save()

        
        # 1. Deposit
        deposit = Deposit.objects.create(
            transaction_type="PAYMENT",
            payment_method="TRANSFER",
            bank=bank,
            maker=change_request.maker,
            # checker=checker_edir_user,
            image=change_request.image,
            payment_status="Paid"
        )

        # 2. Bank Balance
        # bank.amount += int(payment_amount)
        # bank.save()

        # 3. Transaction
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
        # change_request.status = "APPROVED"
        # change_request.checker = checker_edir_user
        # change_request.trx = trx
        # change_request.approved_at = timezone.now()
        # change_request.save()

        # 5. Link FeeAssignment
        if loan.fee:
            FeeAssignment.objects.create(
                fee=loan.fee,
                user=loan.borrower,
                transaction=trx
            )

    return Response({
        'message': f'Loan #{loan.id} successfully disbursed. Expense record #{expense.id} created.',
        'fee_id': expense.id,
        'status': loan.status
    }, status=status.HTTP_201_CREATED)


# ============================================================================
# 1. MAKER: SUBMIT DISBURSEMENT REQUEST (Selects Bank & Attaches Screenshot)
# ============================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def submit_disbursement_request(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)

    # 1. Committee permission check for Maker
    maker_user = EdirUser.objects.filter(
        user=request.user, 
        edir=loan.edir, 
        is_committee=True, 
        status='Active'
    ).first()

    if not maker_user:
        return Response({'error': 'Unauthorized: Only committee members can initiate disbursements.'}, status=403)

    # 2. Cannot disburse own loan
    if maker_user.id == loan.borrower_id or loan.borrower.user_id == request.user.id:
        return Response({'error': 'Maker-Checker violation: You cannot disburse your own loan.'}, status=400)

    if loan.status != 'PENDING_DISBURSEMENT':
        return Response({'error': f'Cannot disburse a loan in {loan.status} status.'}, status=400)

    bank_id = request.data.get('bank_id')
    image_file = request.FILES.get('image', None)
    payment_date = request.data.get('payment_date', timezone.now().date())
    name = request.data.get('name', f"Loan #{loan.id} - {loan.borrower.full_name}")
    reason = request.data.get('reason', f"Loan Disbursement for {loan.borrower.full_name}")

    if not bank_id:
        return Response({'error': 'Please select the bank account used for disbursement.'}, status=400)

    if not image_file:
        return Response({'error': 'Please attach transfer/payment screenshot proof.'}, status=400)

    bank = get_object_or_404(Bank, id=bank_id, edir=loan.edir, status='Active')

    # Check if a pending disbursement request already exists
    existing_request = TransactionChangeRequest.objects.filter(
        edir=loan.edir,
        new_value__type="LOAN_DISBURSEMENT",
        new_value__loan_id=loan.id,
        status="PENDING"
    ).exists()

    if existing_request:
        return Response({'error': 'A disbursement request for this loan is already pending verification.'}, status=400)

    # Create Maker-Checker Request
    change_request = TransactionChangeRequest.objects.create(
        edir=loan.edir,
        user=loan.borrower,
        maker=maker_user,
        action="CREATE",
        status="PENDING",
        image=image_file,
        new_value={
            "type": "LOAN_DISBURSEMENT",
            "loan_id": loan.id,
            "bank_id": bank.id,
            "bank_name": bank.bank_name,
            "account_number": bank.account_number,
            "amount": float(loan.principal_amount),
            "payment_date": str(payment_date),
            "name": name,
            "reason": reason,
        }
    )

    return Response({
        'message': f'Disbursement request for Loan #{loan.id} submitted. Awaiting verification by another committee member.',
        'request_id': change_request.id
    }, status=status.HTTP_201_CREATED)


# ============================================================================
# 2. CHECKER: VERIFY & APPROVE DISBURSEMENT (Executes Fee, Deposit & FeeAssignment)
# ============================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def approve_disbursement(request, request_id):
    change_request = get_object_or_404(TransactionChangeRequest, id=request_id)

    if change_request.status != "PENDING":
        return Response({'error': f'Request already {change_request.status}.'}, status=400)

    payload = change_request.new_value or {}
    if payload.get("type") != "LOAN_DISBURSEMENT":
        return Response({'error': 'Not a loan disbursement request.'}, status=400)

    # 1. Committee verification for Checker
    checker_user = EdirUser.objects.filter(
        user=request.user, 
        edir=change_request.edir, 
        is_committee=True, 
        status='Active'
    ).first()

    if not checker_user:
        return Response({'error': 'Unauthorized: Only committee members can verify disbursements.'}, status=403)

    # 2. Checker CANNOT be the Maker (Maker != Checker)
    if checker_user.id == change_request.maker_id:
        return Response({'error': 'Maker-Checker violation: The creator of this disbursement request cannot verify it.'}, status=400)

    loan = get_object_or_404(Loan, id=payload.get("loan_id"))
    bank = get_object_or_404(Bank, id=payload.get("bank_id"))

    # 3. Checker CANNOT be the Borrower
    if checker_user.id == loan.borrower_id or loan.borrower.user_id == request.user.id:
        return Response({'error': 'Maker-Checker violation: You cannot verify your own loan disbursement.'}, status=400)

    disbursement_amount = Decimal(str(payload.get("amount", loan.principal_amount)))
    payment_date = payload.get("payment_date", timezone.now().date())
    name = payload.get("name", f"Loan #{loan.id} - {loan.borrower.full_name}")
    reason = payload.get("reason", f"Loan Disbursement for {loan.borrower.full_name}")

    with db_transaction.atomic():
        # A. Execute Fee.objects.create (Expense)
        expense = Fee.objects.create(
            edir=loan.edir,
            category="Loan",
            supported_member=loan.borrower,
            payment_date=payment_date,
            name=name,
            reason=reason,
            amount=disbursement_amount,
            status="Active",
            fee_type="Expense",
        )

        # B. Execute Deposit.objects.create (Withdrawal from Edir Bank)
        deposit = Deposit.objects.create(
            transaction_type="WITHDRAW",
            payment_method="TRANSFER",
            bank=bank,
            maker=change_request.maker,
            checker=checker_user,
            image=change_request.image,
            payment_status="Paid"
        )

        # C. Deduct Bank Balance
        bank.amount -= int(disbursement_amount)
        bank.save()

        # D. Execute Transaction.objects.create
        trx = Transaction.objects.create(
            edir=loan.edir,
            transaction_type="WITHDRAW",
            amount=int(disbursement_amount),
            payment_method="TRANSFER",
            deposit=deposit,
            user=loan.borrower,
            payment_status="Paid"
        )

        # E. Finalize Change Request
        change_request.status = "APPROVED"
        change_request.checker = checker_user
        change_request.trx = trx
        change_request.approved_at = timezone.now()
        change_request.comment = request.data.get('comment', 'Disbursement verified & approved.')
        change_request.save()

        # F. Update Loan Record: Activate and start interest clock
        loan.fee = expense
        loan.status = 'ACTIVE'
        loan.disbursed_at = timezone.now()
        loan.last_interest_date = timezone.now()
        loan.save()

        # G. Execute FeeAssignment.objects.create
        FeeAssignment.objects.create(
            fee=expense,
            user=loan.borrower,
            transaction=trx
        )

    return Response({
        'message': f'Disbursement verified successfully. Loan #{loan.id} is now ACTIVE.',
        'fee_id': expense.id,
        'transaction_id': trx.id
    }, status=status.HTTP_200_OK)


# ============================================================================
# 3. CHECKER: REJECT DISBURSEMENT REQUEST
# ============================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reject_disbursement(request, request_id):
    change_request = get_object_or_404(TransactionChangeRequest, id=request_id)

    if change_request.status != "PENDING":
        return Response({'error': f'Request already {change_request.status}.'}, status=400)

    checker_user = EdirUser.objects.filter(
        user=request.user, edir=change_request.edir, is_committee=True, status='Active'
    ).first()

    if not checker_user or checker_user.id == change_request.maker_id:
        return Response({'error': 'Unauthorized or Maker-Checker violation.'}, status=403)

    change_request.status = "REJECTED"
    change_request.checker = checker_user
    change_request.approved_at = timezone.now()
    change_request.comment = request.data.get('comment', 'Disbursement screenshot rejected.')
    change_request.save()

    return Response({'message': 'Disbursement request rejected.'}, status=status.HTTP_200_OK)

# In loan/views.py:

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_pending_loan_badge_count(request, edir_id):
    current_edir_user = EdirUser.objects.filter(
        user=request.user, 
        edir_id=edir_id, 
        status='Active'
    ).first()

    if not current_edir_user:
        return Response({'count': 0}, status=status.HTTP_200_OK)

    # 1. User's own pending loan applications
    my_pending = Loan.objects.filter(
        edir_id=edir_id,
        borrower=current_edir_user,
        status__in=['PENDING_GUARANTORS', 'GUARANTOR_REJECTED', 'PENDING_COMMITTEE', 'PENDING_DISBURSEMENT']
    ).count()

    # 2. Incoming peer guarantor requests awaiting this member's response
    guarantor_pending = LoanGuarantor.objects.filter(
        guarantor=current_edir_user,
        loan__edir_id=edir_id,
        status='PENDING'
    ).exclude(loan__status__in=['CANCELLED', 'REJECTED', 'COMPLETED']).count()

    total_count = my_pending + guarantor_pending

    # 3. If Committee: Add pending loan votes, disbursements, and payment verifications
    if current_edir_user.is_committee:
        # A. Committee loan approvals pending vote
        committee_votes_pending = LoanCommitteeApproval.objects.filter(
            committee_member=current_edir_user,
            loan__edir_id=edir_id,
            status='PENDING'
        ).exclude(loan__status__in=['CANCELLED', 'REJECTED', 'COMPLETED']).count()

        # B. Loans waiting for disbursement (excluding own loan due to maker-checker)
        disbursements_pending = Loan.objects.filter(
            edir_id=edir_id,
            status='PENDING_DISBURSEMENT'
        ).exclude(borrower=current_edir_user).count()

        # C. Payment & Disbursement verification requests (excluding own submissions)
        payment_verifications_pending = TransactionChangeRequest.objects.filter(
            edir_id=edir_id,
            new_value__type__in=["LOAN_REPAYMENT", "LOAN_DISBURSEMENT"],
            status="PENDING"
        ).exclude(maker=current_edir_user).count()

        total_count += (committee_votes_pending + disbursements_pending + payment_verifications_pending)

    return Response({'count': total_count}, status=status.HTTP_200_OK)
