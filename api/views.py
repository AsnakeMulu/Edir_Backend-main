from django.shortcuts import render
from django.db.models import Count, Prefetch, Sum, F, OuterRef, Subquery, Exists, Q
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from rest_framework.decorators import api_view, permission_classes, authentication_classes, parser_classes
from loans.models import LoanConfig, LoanConfigChangeRequest, Loan, LoanGuarantor

from .serializers import EdirUserDetailSerializer, ExpenseChangeRequestSerializer, FeeChangeRequestSerializer, FamilyWithUserSerializer, EdirSerializer, IncomeDetailSerializer, PaymentChangeRequestSerializer, PaymentHistorySerializer, PaymentSerializer, PenaltyConfigurationChangeRequestSerializer, TransactionSerializer, EdirSerializer, FeeSerializer, ChangePasswordSerializer, BankChangeRequestSerializer, EdirUserChangeRequestSerializer, UndepositedTransactionSerializer
from .serializers import BankWithEdirSerializer, EdirDetailSerializer, EdirSerializer, HelpSerializer, EventSerializer, FeeDetailSerializer, FeeAssignmentSerializer, EdirChangeRequestSerializer, ExpenseChangeRequestSerializer, ExpenseDetailSerializer, FamilyChangeRequestSerializer, SimpleDepositSerializer, EdirDetailOnDashboardSerializer, SimpleEdirUserSerializer, NotificationSerializer, EdirJoinRequestSerializer, PenaltyConfigurationSerializer
from rest_framework.permissions import IsAuthenticated, AllowAny
from .models import Deposit, DepositChangeRequest, EdirChangeRequest, EdirUserChangeRequest, ExpenseChangeRequest, FeeAssignmentTrxChangeRequest, FeeChangeRequest, Family, Edir, Fee, FeeAssignment, Bank, EdirUser, FeePenalty, Help, Event, IncomeChangeRequest, PenaltyConfigurationChangeRequest, Transaction, BankChangeRequest, TransactionChangeRequest, UserChangeRequest, FamilyChangeRequest, Notification, PenaltyConfiguration
from .pagination import AmbaPagination
from django.utils import timezone
from django.db import transaction
from decimal import Decimal
import traceback
import uuid
import json
import os
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from rest_framework.parsers import MultiPartParser, FormParser
from django.forms.models import model_to_dict
from core.audit import model_to_json, audit_log
from django.core.serializers.json import DjangoJSONEncoder
from api.notification_service import create_notification
from core.penality_services import calculate_penalty

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    Paragraph,
    Spacer,
    PageBreak,
)
from django.http import FileResponse
from django.utils import timezone
from datetime import datetime, timedelta
from io import BytesIO
# import firebase_admin
# from firebase_admin import credentials, messaging
# firebase_key_path = os.path.join(
#     settings.BASE_DIR,
#     "core",
#     "hibret-amba-firebase-adminsdk-fbsvc-cdff8f4067.json"
# )
# cred = credentials.Certificate(firebase_key_path)
# firebase_admin.initialize_app(cred)

User = get_user_model()

# Members
@api_view(['GET'])
@permission_classes([IsAuthenticated])  
def members_list(request, edir_id=None):
    try:
        edir = Edir.objects.get(id=edir_id)
        
        edir_users = EdirUser.objects.filter(
            edir=edir,
            status="Active"
        ).order_by("-id")
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(edir_users, request)
        serializer = SimpleEdirUserSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_MEMBER_LISTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id, "error": str(e), "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])  
def member_requests(request, edir_id=None):
    try:
        edir = Edir.objects.get(id=edir_id)
        
        userRequest = EdirUserChangeRequest.objects.filter(edir=edir, status="PENDING")
        serializer = EdirUserChangeRequestSerializer(userRequest, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK) 

    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_MEMBER_REQUESTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id, "error": str(e), "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
@api_view(['GET'])
@permission_classes([IsAuthenticated])  
def member_request(request, user_id=None):
    try:
        edir_user = EdirUser.objects.get(id=user_id)
        
        userRequest = EdirUserChangeRequest.objects.filter(edir_user=edir_user, status="PENDING")
        serializer = EdirUserChangeRequestSerializer(userRequest, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK) 

    except EdirUser.DoesNotExist:
        return Response({"error": "Edir user not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id, "error": str(e), "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])  # or your custom permission
def active_members_list(request, edir_id=None):
    try:
        edir = Edir.objects.get(id=edir_id)
        edir_users = EdirUser.objects.filter(
            edir=edir,
            status="Active"
        )

        serializer = EdirUserDetailSerializer(edir_users, many=True, context={"edir_id": edir.id})
        return Response(serializer.data, status=status.HTTP_200_OK) 
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_ACTIVE_MEMBER_LISTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id, "error": str(e), "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# change password and user context
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_detail(request, user_id, edir_id=None):
    edir= None
    try:
        user = User.objects.get(id=user_id)
        membership = None
        if edir_id is not None:
            edir = Edir.objects.get(id=edir_id)
            membership = EdirUser.objects.filter(user=user, edir=edir).first()
        else:
            membership = EdirUser.objects.filter(user=user).first()

        serializer = EdirUserDetailSerializer(membership)
        return Response(serializer.data, status=status.HTTP_200_OK)

    except User.DoesNotExist:
        return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="MEMBER_DETAIL",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "edir_id": edir_id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# Member detail
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def member_details(request, user_id):
    try:
        membership = EdirUser.objects.get(id=user_id)
        serializer = EdirUserDetailSerializer(membership)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except EdirUser.DoesNotExist:
        return Response({"error": "EdirUser not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="MEMBER_DETAILS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "error": str(e), 
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_member(request, member_id):
    try:
        member = EdirUser.objects.select_related("edir").get(id=member_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=member.edir,
            status="Active"
        ).first()
        member_request = EdirUserChangeRequest.objects.create(
            edir_user=member,
            edir=member.edir,
            action="UPDATE",
            old_value= model_to_json(member, exclude=["updated_date"]), 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_MEMBER_REQUEST",
            request=request,
            status="SUCCESS",
            request_data= request.data,
            extra_data={
                "user_id": member_id,
                "maker": maker,
            },
        )
        return Response({"message": "Update member request sent for approval successfully"}, status=status.HTTP_201_CREATED)
    except EdirUser.DoesNotExist:
        return Response({"error": "Member not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": member_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['POST'])
@permission_classes([AllowAny])
def self_register(request):
    try:
        log_data = request.data.copy()
        log_data.pop("password", None)
        log_data.pop("re_password", None)
        data = request.data  

        full_name = data.get('full_name')
        phone_number = data.get('phone_number')
        address = data.get('address')
        password = data.get('password')

        if not full_name or not phone_number:
            return Response({'error': 'full_name and phone_number are required'}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.create(
            phone_number=phone_number,
            password=make_password(password),
        )
        user.save()
        member_request = UserChangeRequest.objects.create(
            user=user,
            action="CREATE",
            new_value=model_to_dict(user, exclude=["password","last_login", "user_permissions","updated_date"]),
            maker=user,
            status="CREATED",
        )
        edir_user = EdirUser.objects.create(
            user=user,
            phone_number = phone_number,
            full_name=full_name,
            address=address,
            # joined_date=timezone.now(),
        )
        create_notification(
            user=edir_user,
            title="Self Registration",
            message=f"Dear {edir_user.full_name}, You have been registered successfully.",
            reference_id = member_request.id,
            notification_type="Member",
        )
        audit_log(
            action="SELF_REGISTRATION",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "phone_number": phone_number,
                "full_name": full_name,
            },
        )
        return Response({'message': 'Registration successful'})
    except Exception as e:
        audit_log(
            action="SELF_REGISTRATION",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"phone_number": phone_number,
                        "full_name": full_name,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['POST'])
def admin_create_user(request, edir_id):
    try:
        data = request.data  

        full_name = data.get('full_name')
        phone_number = data.get('phone_number')
        gender = data.get('gender')
        marital_status = data.get('marital_status')
        profession = data.get('profession')
        address = data.get('address')
        is_committee = data.get('is_committee', False)

        if not full_name or not phone_number:
            return Response({'error': 'full_name and phone_number are required'}, status=status.HTTP_400_BAD_REQUEST)
        
        edir = Edir.objects.get(id=edir_id)

        #check if the edir have two committee
        committee_count = EdirUser.objects.filter(
            edir=edir,
            is_committee=True,
            status='Active'
        ).count()
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if committee_count < 2:
            if not is_committee:  # user is not committee
                return Response(
                    {"error": "Please add the second committee before adding members."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            else:
                # allow direct save (committee user)
                is_user_exist = User.objects.filter(phone_number=phone_number).exists()
                if not is_user_exist:
                    user = User.objects.create(
                        phone_number=phone_number,
                    )
                    user.set_unusable_password()
                    user.save()
                    UserChangeRequest.objects.create(
                        user=user,
                        action="CREATE",
                        new_value=request.data,
                        maker=request.user,
                        status="CREATED",
                    )
                
                user = User.objects.filter(phone_number=phone_number).first()
                edir_user = EdirUser.objects.create(
                    user=user,
                    edir=edir,
                    phone_number= phone_number,
                    full_name=full_name,
                    gender=gender,
                    marital_status=marital_status,
                    profession=profession,
                    address=address,
                    is_committee=bool(is_committee),
                    joined_date=timezone.now(),
                )
                member_request = EdirUserChangeRequest.objects.create(
                    edir_user=edir_user,
                    edir=edir,
                    action="CREATE",
                    new_value=request.data,
                    maker=maker,
                    status="CREATED",
                )
                create_notification(
                    user=edir_user,
                    title="Adding the first Committee",
                    message=f"Welcome {edir_user.full_name}! You were added to edir {edir.name} by {maker.full_name}.",
                    reference_id = member_request.id,
                    notification_type="Member",
                )
                audit_log(
                    action="ADD_COMMITTEE_MEMBER",
                    request=request,
                    status="SUCCESS",
                    request_data= request.data,
                    extra_data={
                        "edir_user_id": edir_user.id,
                        "edir_id": edir_id
                    },
                )
            return Response({'message': 'Committee member added successfully'}, status=status.HTTP_201_CREATED)
        else:
            member_request = EdirUserChangeRequest.objects.create(
                edir=edir,
                action="CREATE",
                new_value=request.data,
                phone_number= phone_number,
                status="PENDING",
                maker=maker,
            )
            audit_log(
                action="CREATE_MEMBER_REQUEST",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "phone_number": phone_number,
                    "request_id": member_request.id,
                    "edir_id": edir_id
                },
            )
            return Response(
                {"message": "Member creation request sent for approval"},
                status=status.HTTP_201_CREATED
            )

    except Edir.DoesNotExist:
        return Response({'error': 'Edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="CREATE_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id, 
                        "maker": maker.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_member (request, id):
    try:
        change = EdirUserChangeRequest.objects.get(id=id)
        edir = change.edir
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        data = change.new_value
        edir_user=change.edir_user
        
        full_name = data.get('full_name')
        phone_number = data.get('phone_number')
        gender = data.get('gender')
        marital_status = data.get('marital_status')
        profession = data.get('profession')
        address = data.get('address')
        is_committee = data.get('is_committee', False)
        
        if change.action == "CREATE" or change.action == "JOIN":
            is_user_exist = User.objects.filter(phone_number=phone_number).exists()
            if not is_user_exist:
                user = User.objects.create(
                    phone_number=phone_number,
                )
                user.set_unusable_password()
                user.save()
            edir_user = None
            user = User.objects.filter(phone_number=phone_number).first()
            is_user_has_no_edir = EdirUser.objects.filter(Q(user=user, edir__isnull=True)).exists()
            if is_user_has_no_edir:
                edir_user = EdirUser.objects.filter(Q(user=user, edir__isnull=True)).first()
                edir_user.edir = edir
                edir_user.full_name = full_name
                edir_user.gender=gender
                edir_user.marital_status=marital_status
                edir_user.profession=profession
                edir_user.address=address
                edir_user.is_committee=bool(is_committee)
                edir_user.joined_date=timezone.now()
                edir_user.save()
            else:  
                edir_user = EdirUser.objects.create(
                    user=user,
                    edir=edir,
                    phone_number= phone_number,
                    full_name=full_name,
                    gender=gender,
                    marital_status=marital_status,
                    profession=profession,
                    address=address,
                    is_committee=bool(is_committee),
                    joined_date=timezone.now(),
                )
            
            change.edir_user = edir_user
            create_notification(
                user=edir_user,
                title="Member creation approved",
                message=f"Dear {edir_user.full_name}! welcome to hibret amba. together we can",
                reference_id = edir_user.id,
                notification_type="Member",
            )
            create_notification(
                user=change.maker,
                title="Member creation approved",
                message=f"Dear {change.maker.full_name}! your member creation request ({edir_user.phone_number}) was approved by {checker.full_name}",
                reference_id = edir_user.id,
                notification_type="Member",
            )
            audit_log(
                action="APPROVE_CREATE_MEMBER",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "phone_number": phone_number,
                    "user_id": edir_user.id,
                    "checker_id": checker.id
                },
            )
        elif change.action == "UPDATE":
            edir_user.phone_number = phone_number
            edir_user.full_name = full_name
            edir_user.address = address
            edir_user.gender = gender
            edir_user.marital_status = marital_status
            edir_user.profession = profession
            edir_user.is_committee = bool(is_committee)
            edir_user.updated_date=timezone.now()
            edir_user.save()
            if change.maker.id != edir_user.id:
                create_notification(
                    user=edir_user,
                    title="Member update request approved",
                    message=f"Dear {edir_user.full_name}! your profile information is updated, initiated by{change.maker.full_name} and approved by {checker.full_name}",
                    reference_id = edir_user.id,
                    notification_type="Member",
                )
            create_notification(
                user=change.maker,
                title="Member update request approved",
                message=f"Dear {change.maker.full_name}! your member update request ({edir_user.phone_number}) was approved by {checker.full_name}",
                reference_id = edir_user.id,
                notification_type="Member",
            )
            audit_log(
                action="APPROVE_UPDATE_MEMBER",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "phone_number": phone_number,
                    "user_id": edir_user,
                    "checker_id": checker.id
                },
            )

        elif change.action == "DISABLE":
            change.comment = data.get("reason")

            edir_user.status = "Not Active"
            edir_user.updated_date = timezone.now()
            edir_user.save()
            create_notification(
                user=change.maker,
                title="Member disable request approved",
                message=f"Dear {change.maker.full_name}! Your disable member request ({edir_user.phone_number}) was approved by {checker.full_name}",
                reference_id = edir_user.id,
                notification_type="Member",
            )
            audit_log(
                action="APPROVE_DEACTIVATE_MEMBER",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "phone_number": phone_number,
                    "user_id": edir_user,
                    "checker_id": checker.id
                },
            )

        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        return JsonResponse({"message": "The request was approved successfully", }, status=200)
    except EdirUserChangeRequest.DoesNotExist:
        return JsonResponse({"error": "The change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="APPROVE_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "cheker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_member (request, id):
    try:
        change = EdirUserChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()     
        create_notification(
            user=change.maker,
            title=f"Member {change.action} request rejected",
            message=f"Dear {change.maker.full_name}! your {change.action} member request for ({change.phone_number}) was rejected by {checker.full_name} with reason {reason}.",
            reference_id = change.id,
            notification_type="Member",
        ) 
        audit_log(
            action="REJECT_MEMBER",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "rejection_reason": reason,
                "checker_id": checker.id
            },
        )
        return JsonResponse({
            "message": "Member request rejected successfully",
        }, status=200)
    except EdirUserChangeRequest.DoesNotExist:
        return JsonResponse({"error": "The change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_MEMBER",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "cheker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_member (request, id):
    try:
        change = EdirUserChangeRequest.objects.get(id=id)
        # reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        # change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"Member {change.action} request cancelled",
            message=f"Dear {change.maker.full_name}! your {change.action} member request was cancelled successfully",
            reference_id = change.id,
            notification_type="Member",
        ) 
        audit_log(
            action="CANCEL_MEMBER_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_id": checker.id
            },
        )
        return JsonResponse({"message": "Member request cancelled successfully"}, status=200)
    except EdirUserChangeRequest.DoesNotExist:
        return JsonResponse({"error": "The change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "cheker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def member_request_count(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        count = EdirUserChangeRequest.objects.filter(
            edir=edir,
            status="PENDING",
        ).count()

        return Response( count)
    except Exception as e:
        audit_log(
            action="COUNT_MEMBER_REQUESTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        # "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to count pending member requests"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def check_user_in_edir(request, edir_id, phone_number):
    try:
        edir = Edir.objects.get(id=edir_id) 
        user = User.objects.filter(phone_number=phone_number).first()

        if user:
            is_member = EdirUser.objects.filter(user=user, edir=edir).exists()
            if is_member:
                return Response({
                    "exists": True,
                    "message": "User is already a member of this edir"
                }, status=200)

        has_pending = EdirUserChangeRequest.objects.filter(
            phone_number=phone_number,
            edir=edir,
            status="PENDING"
        ).exists()

        if has_pending:
            return Response({
                "exists": True,
                "message": "User already has a pending request"
            }, status=200)
        
        return Response({
            "exists": False,
            "message": "User is not a member and has no pending request"
        }, status=200)
    
    except Edir.DoesNotExist:
        return Response({ "error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="CHECK_USER_EXIST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id, 
                        "phone_number": phone_number,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# login
@csrf_exempt
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])  # allow unauthenticated users
def set_new_password(request):
    phone_number = request.data.get("phone_number")
    password = request.data.get("password")

    if not phone_number or not password:
        return Response(
            {"error": "Phone number and password are required"},
            status=status.HTTP_400_BAD_REQUEST
        )
    try:
        user = User.objects.get(phone_number=phone_number)
        # Only allow if the user has no usable password
        if user.has_usable_password():
            return Response(
                {"error": "User already has a password. Please login instead."},
                status=status.HTTP_400_BAD_REQUEST
            )
        # Set password
        user.set_password(password)
        user.save()
        refresh = RefreshToken.for_user(user)
        # create_notification(
        #     user=user,
        #     title=f"Set your first password",
        #     message=f"Dear Member( {user.phone_number})! you have successfully setted your first password.",
        #     reference_id = user.id,
        #     notification_type="Member",
        # ) 
        audit_log(
                action="SET_NEW_PASSWORD",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "phone_number": phone_number,
                    "user_id": user.id
                },
            )
        return Response({"message": "Password set successfully"}, status=status.HTTP_200_OK)
    except User.DoesNotExist:
        return Response(
            {"error": f"Phone {phone_number} does not exist"},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        audit_log(
            action="SET_NEW_PASSWORD",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"phone_number": phone_number,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# login
@api_view(["POST"])
@permission_classes([AllowAny])  
def check_phone(request):
    phone_number = request.data.get("phone_number")
    if not phone_number:
        return Response({"error": "Phone number is required"}, status=400)

    try:
        user = User.objects.get(phone_number=phone_number)
        return Response({
            "exists": True,
            "has_password": user.has_usable_password()
        })
    except User.DoesNotExist:
        return Response(
            {"exists": False, "error": f"Phone {phone_number} not exist"},
            status=404
        )
    except Exception as e:
            audit_log(
                action="CHECK_PHONE",
                request=request,
                status="FAILED",
                request_data=request.data,
                extra_data={"phone_number": phone_number,
                            "error": str(e),
                            "traceback":traceback.format_exc()}
            )
            return Response(
                {'error': 'Internal server error'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

#login and registration
@api_view(['GET'])
@permission_classes([AllowAny])
def check_user_phone(request, phone_number):
    try:
        if not phone_number:
            return Response({'error': 'Phone number is required.'}, status=status.HTTP_400_BAD_REQUEST)

        exists = User.objects.filter(phone_number=phone_number).exists()
        edir_user_exists = EdirUser.objects.filter(phone_number=phone_number).exists()
        return Response({
            "phone_number": phone_number,
            "exists": exists,
            "edir_user_exists": edir_user_exists
        }, status=status.HTTP_200_OK)
    except Exception as e:
        audit_log(
            action="CHECK_MEMBER_PHONE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"phone_number": phone_number,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def deactivate_member(request, member_id):
    try:
        user = EdirUser.objects.get(id=member_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=user.edir,
            status="Active"
        ).only("id").first()
        member_request = EdirUserChangeRequest.objects.create(
            edir_user=user,
            edir=user.edir,
            action="DISABLE",
            old_value= model_to_json(user, exclude=["updated_date"]), 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        create_notification(
            user=maker,
            title="Member deactivation request",
            message=f"Dear {user.full_name}! There is a request sent for approval to deactivate your account from edir {user.edir.name}.",
            reference_id = member_request.id,
            notification_type="Member",
        )
        audit_log(
            action="DEACTIVATE_MEMBER_REQUEST",
            request=request,
            status="SUCCESS",
            extra_data={
                "user_id": user.id,
                "maker_id": maker.id,
            },
        )
        return JsonResponse({
            "message": "Member deactivation request sent for approval successfully",
        }, status=200)
    except EdirUser.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    except Exception as e:
        audit_log(
            action="DEATIVATE_MEMBER_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": member_id,
                        "maker_user_id": request.user.id,
                        "error": str(e)}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['POST'])
def add_family(request, user_id):
    try:
        user = EdirUser.objects.get(id=user_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=user.edir,
            status="Active"
        ).only("id").first()

        fam_request = FamilyChangeRequest.objects.create(
            edir_user=user,
            action="CREATE",
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        create_notification(
            user=user,
            title="Create Family Request",
            message=f"Dear {user.full_name}! There is a request sent for approval to add a family member for you by {maker.full_name}.",
            reference_id = fam_request.id,
            notification_type="Family",
        )
        audit_log(
            action="ADD_FAMILY_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "maker_id":maker.id,
                "user_id": user_id
            },
        )
        return Response({'message': 'family added by admin'}, status=status.HTTP_201_CREATED)
    except EdirUser.DoesNotExist:
        return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="ADD_FAMILY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_family_list(request, user_id):
    try:
        user = EdirUser.objects.get(id=user_id)
        family = Family.objects.filter(user=user, status="Active").order_by("-id")
        # serializer = FamilyWithUserSerializer(family, many=True)
        
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(family, request)
        serializer = FamilyWithUserSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
        # return Response(serializer.data)
    except EdirUser.DoesNotExist:
        return Response({"detail": "Member not added"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FAMILY_LIST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_family_requests(request, user_id):
    try:
        user = EdirUser.objects.get(id=user_id)
        
        family_request = FamilyChangeRequest.objects.filter(edir_user=user, status="PENDING")
        serializer = FamilyChangeRequestSerializer(family_request, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)
    except User.DoesNotExist:
        return Response({"detail": "Partner not added"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FAMILY_LIST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def family_detail(request, family_id):
    try:
        family = Family.objects.get(id=family_id)
        if request.method == 'GET':
            serializer = FamilyWithUserSerializer(family)
            return Response(serializer.data)
        
        elif request.method in ['PUT', 'PATCH']:
            serializer = FamilyWithUserSerializer(family, data=request.data, partial=True)
            if serializer.is_valid():
                current_user = EdirUser.objects.filter(
                    user=request.user,
                    edir=family.user.edir,
                    status="Active"
                ).only("id").first()
                family_request = FamilyChangeRequest.objects.create(
                    family=family,
                    edir_user=family.user,
                    action="UPDATE",
                    old_value= model_to_json(family, exclude=["updated_date"]), 
                    new_value=request.data,
                    maker=current_user,
                    status="PENDING",
                )
                create_notification(
                    user=current_user,
                    title="Update family request",
                    message=f"Dear {family.user.full_name}! Your family ({family.user.full_name}) update request was sent for approval by {current_user.full_name}.",
                    reference_id = family_request.id,
                    notification_type="Family",
                )
                audit_log(
                    action="UPATE_FAMILY_REQUEST",
                    request=request,
                    status="SUCCESS",
                    request_data=request.data,
                    extra_data={
                        "maker_id":current_user.id,
                        "user_id": family.user.id
                    },
                )
                return Response(serializer.data, status=status.HTTP_200_OK)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    except Family.DoesNotExist:
        return Response({"detail": "Family not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FAMILY_DETAIL",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"family_id": family_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def deactivate_family(request, family_id):
    try:
        family = Family.objects.get(id=family_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=family.user.edir,
            status="Active"
        ).only("id").first()

        family_request = FamilyChangeRequest.objects.create(
            family=family,
            edir_user=family.user,
            action="DISABLE",
            old_value= model_to_json(family, exclude=["updated_date"]), 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        create_notification(
            user=maker,
            title="Deactivate family request",
            message=f"Dear {family.user.full_name}! your family ({family.user.full_name}) deactivate request was sent for approval by {maker.full_name}.",
            reference_id = family_request.id,
            notification_type="Family",
        )
        audit_log(
            action="DEACTIVATE_FAMILY_REQUEST",
            request=request,
            status="SUCCESS",
            request_data= request.data,
            extra_data={
                "maker_id":maker.id,
                "user_id": family.user.id
            },
        )
        return JsonResponse({"message": "Family deactivated successfully",}, status=200)
    except Family.DoesNotExist:
        return JsonResponse({"error": "Family not found"}, status=404)
    except Exception as e:
        audit_log(
            action="DEACTIVATE_FAMILY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"family_id": family_id,
                        "maker_user_id": request.user.id,
                        "error": str(e)}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_family(request, id):
    try:
        change = FamilyChangeRequest.objects.get(id=id)
        edir_user = change.edir_user
        family=change.family
        data = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir_user.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        full_name = data.get('full_name')
        gender = data.get('gender')
        relationship = data.get('relationship')
        profession = data.get('profession')
        
        if change.action == "CREATE":
            family = Family.objects.create(
                user=edir_user,
                full_name=full_name,
                gender=gender,
                relationship=relationship,
                profession=profession,
                created_date=timezone.now(),
            )
            change.family = family
            create_notification(
                user=change.maker,
                title="Family create request approved",
                message=f"Dear {change.maker.full_name}! {edir_user.full_name} family ({family.full_name}) create request was approved by {checker.full_name}",
                reference_id = change.id,
                notification_type="Family",
            )
            if change.maker.id != edir_user.id:
                create_notification(
                    user=change.maker,
                    title="Family create request approved",
                    message=f"Dear {edir_user.full_name}! Your family  {family.full_name} was added. The request was summited by {change.maker.full_name} and approved by {checker.full_name}",
                    reference_id = change.id,
                    notification_type="Family",
                )
            audit_log(
                action="APPROVE_CREATE_FAMILY",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "family_id": family.id,
                    "family_request_id": id,
                    "user_id": edir_user.id,
                    "checker_id": checker.id
                },
            )
        elif change.action == "UPDATE":
            family.full_name = full_name
            family.gender = gender
            family.relationship = relationship
            family.profession = profession
            family.save()
            create_notification(
                user=change.maker,
                title="Family update request approved",
                message=f"Dear {change.maker.full_name}! {edir_user.full_name} family ({family.full_name}) update request was approved by {checker.full_name}",
                reference_id = change.id,
                notification_type="Family",
            )
            if change.maker.id != edir_user.id:
                create_notification(
                    user=change.maker,
                    title="Family update request approved",
                    message=f"Dear {edir_user.full_name}! Your family  {family.full_name} was updated. The request was summited by {change.maker.full_name} and approved by {checker.full_name}",
                    reference_id = change.id,
                    notification_type="Family",
                )
            audit_log(
                action="APPROVE_UPDATE_FAMILY",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "family_id": family.id,
                    "family_request_id": id,
                    "user_id": edir_user,
                    "checker_id": checker.id
                },
            )
        elif change.action == "DISABLE":
            change.comment = data.get("reason")

            family.status = "Not Active"
            family.updated_date = timezone.now()
            family.save()
            create_notification(
                user=change.maker,
                title="Family disable request approved",
                message=f"Dear {change.maker.full_name}! {edir_user.full_name} family ({family.full_name}) disable request was approved by {checker.full_name}",
                reference_id = change.id,
                notification_type="Family",
            )
            if change.maker.id != edir_user.id:
                create_notification(
                    user=change.maker,
                    title="Family disable request approved",
                    message=f"Dear {edir_user.full_name}! Your family  {family.full_name} was disabled. The request was summited by {change.maker.full_name} and approved by {checker.full_name}",
                    reference_id = change.id,
                    notification_type="Family",
                )
            audit_log(
                action="APPROVE_DISABLE_FAMILY",
                request=request,
                status="SUCCESS",
                extra_data={
                    "family_id": family.id,
                    "family_request_id": id,
                    "user_id": edir_user.id,
                    "checker_id": checker.id
                },
            )
        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        return JsonResponse({"message": "Family request approved successfully"}, status=200)
    except FamilyChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Family change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="APPROVE_FAMILY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_family(request, id):
    try:
        change = FamilyChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir_user.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"Family {change.action} request rejected",
            message=f"Dear {change.maker.full_name}! {change.edir_user.full_name} family {change.action} request was rejected by {checker.full_name} with reason {reason}.",
            reference_id = change.id,
            notification_type="Family",
        )
        audit_log(
            action="REJECT_FAMILY_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "family_request_id": id,
                "reason": reason,
                "checker_id": checker.id
            },
        )
        return JsonResponse({"message": "Family request rejected successfully",}, status=200)
    except FamilyChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Family change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_FAMILY",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e), 
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_family(request, id):
    try:
        change = FamilyChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir_user.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=checker,
            title="Family Request Cancelled",
            message=f"Dear {checker.full_name}, Your request to {change.action} a family member ({change.edir_user.full_name}) was cancelled successfully. ",
            reference_id = id,
            notification_type="Family",
        )
        audit_log(
            action="CANCEL_FAMILY",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "family_request_id": id,
                "checker_id": checker.id
            },
        )
        return JsonResponse({"message": "Family request cancelled successfully",}, status=200)
    except FamilyChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Family change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_FAMILY",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_edir(request):
    try:
        #Create Edir
        data = request.data
        edir_user = None
        serializer = EdirSerializer(data=data)
        if serializer.is_valid():
            edir = serializer.save() 

            PenaltyConfiguration.objects.create(
                edir=edir,
                enabled=False,
                calculation_type=PenaltyConfiguration.FLAT,
                initial_value=Decimal("0.00"),
                tolerance_days=0,
                incremental=False,
                increment_interval_days=None,
                increment_value=None,
                maximum_penalty=None,
                percentage_base="FEE",
            )
            LoanConfig.objects.create(
                edir=edir,
                enabled=False,                       # Disabled by default until committee sets policy
                interest_type='FLAT',               # Flat fee by default
                interest_value=Decimal("0.00"),     # 0 fee by default
                min_amount=Decimal("1000.00"),      # 1,000 ETB minimum
                max_amount=Decimal("50000.00"),     # 50,000 ETB maximum
                min_guarantors=2,                   # At least 2 guarantors
                max_active_guarantees_per_member=2, # Member can guarantee up to 2 active loans
                max_duration_months=6,              # 6 months tenure
                requires_all_committee_approval=True # Requires unanimous sign-off
            )
            has_no_edir = EdirUser.objects.filter(user=request.user, edir__isnull=True).exists()
            if has_no_edir:
                edir_user = EdirUser.objects.filter(user=request.user, edir__isnull=True).first()     
                edir_user.edir = edir
                edir_user.is_committee=True
                edir_user.joined_date = timezone.now()
                edir_user.save()
                audit_log(
                    action="ADD_EDIR_CREATOR",
                    request=request,
                    status="SUCCESS",
                    extra_data={
                        "edir_id": edir.id,
                        "user_id": edir_user.id
                    },
                )
            else:
                # Add creator as committee member of the Edir
                id = request.data.get('id')
                current_user = None
                if id is not None:
                    current_user = EdirUser.objects.filter(user=request.user, edir_id = id).first()
                else:
                    current_user = EdirUser.objects.filter(user=request.user).first()
                edir_user = EdirUser.objects.create(
                    user=request.user,
                    edir=edir,
                    phone_number = current_user.phone_number,
                    full_name=current_user.full_name,
                    address = current_user.address,
                    gender = current_user.gender,
                    marital_status = current_user.marital_status,
                    profession= current_user.profession,
                    image =current_user.image,
                    is_committee=True,
                    status="Active",
                    joined_date=timezone.now()
                )
                audit_log(
                    action="ADD_EDIR_CREATOR",
                    request=request,
                    status="SUCCESS",
                    extra_data={
                        "edir_id": edir.id,
                        "user_id": edir_user.id
                    },
                )
            EdirUserChangeRequest.objects.create(
                edir_user=edir_user,
                action="ADD_MEMBER",
                maker=edir_user,
                new_value=model_to_json(edir_user),
                status="CREATED", 
            )
            edir_request = EdirChangeRequest.objects.create(
                edir=edir,
                action="CREATE",
                new_value=data,
                maker=edir_user,
                status="CREATED",
            )
            create_notification(
                user=edir_user,
                title="Edir Created Successfully",
                message=f"Dear {edir_user.full_name}, You have created an edir {edir.name} successfully. ",
                reference_id = edir.id,
                notification_type="Family",
            )
            audit_log(
                action="CREATE_EDIR",
                request=request,
                status="SUCCESS",
                extra_data={
                    "edir_id": edir.id,
                    "request_id": edir_request.id,
                    "maker_user_id": request.user.id
                },
            )
            return Response({'message':'Edir created successfully'}, status=status.HTTP_201_CREATED)
        else:
            return Response({'error': 'Bad request error', 'details': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        audit_log(
            action="CREATE_EDIR",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_edir_by_code(request):
    code = request.GET.get('code', '').strip().upper()
    if not code:
        return Response({'error': 'Invitation code is required'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        edir = Edir.objects.get(invitation_code=code, status='Active')
        
        # Check if the user is already a member or already requested
        existing_membership = EdirUser.objects.filter(user=request.user, edir=edir).first()
        is_member = existing_membership is not None and existing_membership.status in ['Active', 'Pending']

        serializer = EdirSerializer(edir)
        data = serializer.data
        data['is_already_member_or_requested'] = is_member

        return Response(data, status=status.HTTP_200_OK)
    except Edir.DoesNotExist:
        return Response({'error': 'No active Edir found with this invitation code.'}, status=status.HTTP_404_NOT_FOUND)

# Dashboard
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user_with_edirs(request):
    id = request.query_params.get('id')
    edirSerializer = None
    eventSerializer = None
    edir = None
    try:
        if id is not None:
            is_user_has_edir = EdirUser.objects.filter(
                edir_id=id,
                user=request.user,
                status="Active"
            ).exists()

            if is_user_has_edir:
                edir = Edir.objects.filter(id=id).first()

        if edir is None:
            edir = Edir.objects.filter(
                ediruser__user=request.user,
                ediruser__status="Active"
            ).first()

        if edir is not None:
            current_user = EdirUser.objects.filter(
                user=request.user,
                edir=edir,
                status="Active"
            ).only("id").first()
            
            edirSerializer = EdirDetailOnDashboardSerializer(edir, context={"request": request})
            
            event = Event.objects.filter(edir=edir, status="Active").order_by("-created_date")[:3]
            eventSerializer = EventSerializer(event, many=True)
            
            payments = (
                Transaction.objects.filter(
                    user=current_user,
                    # edir=edir,
                    payment_status__in=["Paid", "PAID"]
                )
                .prefetch_related(
                    Prefetch(
                        "feeassignment_trx",
                        queryset=FeeAssignment.objects.select_related(
                            "fee",
                            "fee__supported_member",
                        )
                    )
                ).order_by("-created_at")
            )[:5]
            serializer = PaymentSerializer(payments, many=True)  
            return Response({"edir": edirSerializer.data, "events": eventSerializer.data, "payments": serializer.data, "has_edir":True})
        else:
            return Response({"edir": None, "events": None, "payments":None, "has_edir":False})
    except Exception as e:
        audit_log(
            action="DASHBOARD",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user_edirs(request):
    try:
        edirs = Edir.objects.filter(
            ediruser__user=request.user,
            ediruser__status="Active", 
            status="Active"  
        )
        serializer = EdirSerializer(edirs, many=True)
        return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_USER_EDIRS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_popular_edirs(request):
    try:
        excluded_edirs = EdirUser.objects.filter(
            user=request.user,
            status="Active"
        ).values("edir_id")
        excluded_edir_requests = EdirUserChangeRequest.objects.filter(
            phone_number=request.user.phone_number,
            status="PENDING"
        ).values("edir_id")
        
        edirs = Edir.objects.filter(
            status="Active", is_popular = True
        ).exclude(
            Q(id__in=excluded_edirs) |
            Q(id__in=excluded_edir_requests)
        )

        serializer = EdirSerializer(edirs, many=True)
        return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_POPULAR_EDIRS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_requested_edirs(request):
    try:
        edirs = EdirUserChangeRequest.objects.filter(
            phone_number=request.user.phone_number,
            status__in=["PENDING", "REJECTED"],
            action = "JOIN"
        )

        serializer = EdirJoinRequestSerializer(edirs, many=True)
        return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_POPULAR_EDIRS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def join_edir(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        edir_user = EdirUser.objects.filter(
            user=request.user
        ).last()

        if not edir_user:
            return Response(
                {'error': 'Edir user profile not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        if EdirUser.objects.filter(user=request.user, edir=edir, status='Active').exists():
            return Response({'error': 'You are already an active member of this Edir.'}, status=status.HTTP_400_BAD_REQUEST)
        # Check for an existing pending join request
        pending_request = EdirUserChangeRequest.objects.filter(
            phone_number=edir_user.phone_number,
            edir=edir,
            # action="JOIN",
            status="PENDING"
        ).exists()

        if pending_request:
            return Response(
                {
                    'message': 'You already have a pending join request for this Edir.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Create a new join request
        EdirUserChangeRequest.objects.create(
            phone_number=edir_user.phone_number,
            edir=edir,
            action="JOIN",
            edir_user=edir_user,
            maker=edir_user,
            new_value=model_to_json(
                edir_user,
                exclude=["updated_date"]
            ),
            status="PENDING",
        )

        return Response(
            {'message': 'Edir join request submitted successfully'},
            status=status.HTTP_201_CREATED
        )

    except Edir.DoesNotExist:
        return Response(
            {'error': 'Edir not found'},
            status=status.HTTP_404_NOT_FOUND
        )

    except Exception as e:
        audit_log(
            action="JOIN_EDIR_REQUEST",
            request=request,
            status="FAILED",
            extra_data={
                "edir_id": edir_id,
                "user_id": request.user.id,
                "error": str(e)
            }
        )

        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_edir_request (request, id):
    try:
        change = EdirUserChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "CANCELLED"
        change.approved_at = timezone.now()
        change.comment= reason
        change.save()
        audit_log(
            action="CANCEL_EDIR_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id":change.edir.id,
                # "user_id": change.user.id,
            },
        )
        return JsonResponse({"message": "Edir request cancelled successfully"}, status=200)
    except EdirUserChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Edir change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data= request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def leave_edir (request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        edir_user = EdirUser.objects.get(edir=edir, user=request.user)
        reason = request.data.get('reason')

        edir_user.status = "Leaved"
        edir_user.leave_reason = reason
        edir_user.updated_date = timezone.now()
        edir_user.save()
        create_notification(
            user=edir_user,
            title="User Leaved Edir Successfully",
            message=f"Dear {edir_user.full_name}, You have left an edir {edir.name} successfully. ",
            reference_id = edir_user.id,
            notification_type="Edir",
        )
        audit_log(
            action="LEAVE_EDIR",
            request=request,
            status="SUCCESS",
            extra_data={
                "edir_id":edir.id,
                "user_id": edir_user.id
            },
        )
        return JsonResponse({"message": "You have left the Edir successfully"}, status=200)
    except Edir.DoesNotExist:
        return JsonResponse({"error": "Edir is not found "}, status=404)
    except EdirUser.DoesNotExist:
        return JsonResponse({"error": "User is not found in Edir Request"}, status=404)
    except Exception as e:
        audit_log(
            action="LEAVE_EDIR",
            request=request,
            status="FAILED",
            extra_data={"edir_id": edir.id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def disable_edir(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        edir_user = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).first()
        EdirChangeRequest.objects.create(
            edir=edir,
            action="DISABLE",
            old_value= model_to_json(edir, exclude=["updated_date", "users"]), 
            new_value= request.data,
            maker=edir_user,
            status="PENDING",
        )
        audit_log(
            action="DISABLE_EDIR_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id":edir.id,
                "user_id": edir_user.id
            },
        )
        return JsonResponse({"message": "Edir deactivation request recorded successfully"}, status=200)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DISABLE_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir.id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def edir_header(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        serializer = EdirDetailSerializer(edir)
        return Response(serializer.data)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_HEADER_EDIR",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir.id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def edir_detail(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        edirSerializer = EdirSerializer(edir)
        
        bank = Bank.objects.filter(edir=edir, status="Active")
        bankSerializer = BankWithEdirSerializer(bank, many=True)

        changeRequest = EdirChangeRequest.objects.filter(edir=edir, status="PENDING")
        changeRequestSerializer = EdirChangeRequestSerializer(changeRequest, many=True)

        bankRequest = BankChangeRequest.objects.filter(edir=edir, status="PENDING")
        bankRequestSerializer = BankChangeRequestSerializer(bankRequest, many=True)

        penaltyRequest = PenaltyConfigurationChangeRequest.objects.filter(edir=edir, status="PENDING")
        penaltyRequestSerializer = PenaltyConfigurationChangeRequestSerializer(penaltyRequest, many=True)

        # Approved Loan Configuration
        loan_config = LoanConfig.objects.filter(edir=edir).first()

        loan_config_data = None

        if loan_config:
            loan_config_data = {
                'id': loan_config.id,
                'edir': loan_config.edir_id,
                'enabled': loan_config.enabled,
                'interest_type': loan_config.interest_type,
                'interest_value': str(loan_config.interest_value),
                'min_amount': str(loan_config.min_amount),
                'max_amount': str(loan_config.max_amount),
                'min_guarantors': loan_config.min_guarantors,
                'max_loans_per_borrower': loan_config.max_loans_per_borrower,
                'max_ongoing_loan_amount_per_borrower': str(
                    loan_config.max_ongoing_loan_amount_per_borrower
                ),
                'max_active_guarantees_per_member':
                    loan_config.max_active_guarantees_per_member,
                'max_guarantee_liability_per_member': str(
                    loan_config.max_guarantee_liability_per_member
                ),
                'max_duration_months': loan_config.max_duration_months,
                'requires_all_committee_approval':
                    loan_config.requires_all_committee_approval,
            }

        # Pending Loan Configuration Requests
        loan_config_requests = LoanConfigChangeRequest.objects.filter(
            edir=edir,
            status='PENDING'
        ).select_related('maker').order_by('-created_at')

        loan_config_requests_data = [
            {
                'id': item.id,
                'maker': item.maker.full_name or item.maker.phone_number,
                'maker_id': item.maker_id,
                'new_value': item.new_value,
                'status': item.status,
                'created_at': item.created_at,
            }
            for item in loan_config_requests
        ]
        return Response({"edir": edirSerializer.data, 
                         "banks": bankSerializer.data, 
                         "change_requests": changeRequestSerializer.data, 
                         "bank_change_requests": bankRequestSerializer.data,
                         "penalty_requests": penaltyRequestSerializer.data,
                         
                         "loan_config": loan_config_data,
                         "loan_config_requests": loan_config_requests_data,})
    except Edir.DoesNotExist:
        return Response({"error": "Edir is not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="EDIR_DETAILS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_edir(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        EdirChangeRequest.objects.create(
            edir=edir,
            action="UPDATE",
            old_value= model_to_json(edir, exclude=["updated_date", "users"]), 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_EDIR_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id":edir.id,
                "maker_user_id": maker.id
            },
        )
        return Response("Message: Update request submitted successfully.", status=status.HTTP_200_OK)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def approve_edir(request, id):
    try:
        change = EdirChangeRequest.objects.get(id=id)
        edir = change.edir
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        if change.action == "UPDATE":
            edir.name = new.get("name")
            edir.monthly_fee = new.get("monthly_fee")
            edir.address = new.get("address")
            edir.description = new.get("description")
            edir.updated_date = timezone.now()
            edir.save()
            
        elif change.action == "DISABLE":
            edir.status = "Not Active"
            edir.updated_date = timezone.now()
            edir.save()
            change.comment = new.get("reason")
        change.status = "APPROVED"
        change.checker = checker
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Edir {change.action} request Approved.".upper(),
            message=f"Dear {change.maker.full_name}, Your edir {edir.name} {change.action.lower()} request was approved by {checker.full_name}. ",
            reference_id = change.id,
            notification_type="Edir",
        )
        audit_log(
            action=f"APPROVE_{change.action}_EDIR",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir.id,
                "checker_user_id": checker.id
            }
        )
        return Response({"message": "Approved successfully"}, status=status.HTTP_200_OK)
    except EdirChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def reject_edir(request, id):
    try:
        change = EdirChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        edir = change.edir
        change.status = "REJECTED"
        change.checker = checker
        change.comment = reason
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Edir {change.action} request rejected.",
            message=f"Dear {change.maker.full_name}, Your edir {change.action.lower()} request was rejected by {checker.full_name} with reason {reason}. ",
            reference_id = change.id,
            notification_type="Edir",
        )
        audit_log(
            action="REJECT_EDIR",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return Response({"message": "Rejected successfully"},status=status.HTTP_200_OK)
    except EdirChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="REJECT_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def cancel_edir(request, id):
    try:
        change = EdirChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        edir = change.edir
        change.status = "CANCELLED"
        change.checker = checker
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Edir {change.action} request cancelled.",
            message=f"Dear {change.maker.full_name}, Your edir {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Edir",
        )
        audit_log(
            action="CANCEL_EDIR",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return Response(
            {"message": "Edir request Cancelled successfully"},status=status.HTTP_200_OK)
    except EdirChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="CANCEL_EDIR_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()
                        }
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_meeting_date(request, pk):
    try:
        edir = Edir.objects.get(id=pk)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        edir.meeting_date = request.data.get("meeting_date")
        edir.meeting_place = request.data.get("meeting_place")
        edir.save()
        EdirChangeRequest.objects.create(
            edir=edir,
            action="Schedule_meeting",
            new_value=request.data,
            maker=maker,
            status="Scheduled",
        )
        audit_log(
            action="UPDATE_MEETING_DATE",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": pk,
                "user_id": maker.id
            }
        )
        return Response({"message": "Meeting date updated"}, status=200)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=404)
    except Exception as e:
        audit_log(
            action="UPDATE_MEETING_DATE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": pk,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_penalty(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        penalty = PenaltyConfiguration.objects.get(edir=edir)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        PenaltyConfigurationChangeRequest.objects.create(
            penalty = penalty,
            edir=edir,
            action="UPDATE",
            old_value= model_to_json(penalty, exclude=["updated_date"]), 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_PENALTY_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id":edir.id,
                "maker_user_id": maker.id
            },
        )
        return Response("Message: Update request submitted successfully.", status=status.HTTP_200_OK)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except PenaltyConfiguration.DoesNotExist:
            return Response({"error": "Penalty is not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_PENALTY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def approve_penality(request, id):
    try:
        change = PenaltyConfigurationChangeRequest.objects.get(id=id)
        edir = change.edir
        penalty = change.penalty
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        penalty.enabled = new.get("enabled")
        penalty.calculation_type = new.get("calculation_type")
        penalty.initial_value = new.get("initial_value")
        penalty.tolerance_days = new.get("tolerance_days")
        penalty.incremental = new.get("incremental")
        penalty.increment_interval_days = new.get("increment_interval_days")
        penalty.increment_value = new.get("increment_value")
        penalty.maximum_penalty = new.get("maximum_penalty")
        penalty.percentage_base = new.get("percentage_base")
        penalty.updated_date = timezone.now()
        penalty.save()
        
        change.status = "APPROVED"
        change.checker = checker
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Penality {change.action} request Approved.".upper(),
            message=f"Dear {change.maker.full_name}, Your edir {edir.name} penality {change.action.lower()} request was approved by {checker.full_name}. ",
            reference_id = change.id,
            notification_type="Penality",
        )
        audit_log(
            action=f"APPROVE_{change.action}_PENALTY",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir.id,
                "checker_user_id": checker.id
            }
        )
        return Response({"message": "Approved successfully"}, status=status.HTTP_200_OK)
    except PenaltyConfigurationChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_PENALTY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def reject_penality(request, id):
    try:
        change = PenaltyConfigurationChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # edir = change.edir
        change.status = "REJECTED"
        change.checker = checker
        change.comment = reason
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Penality {change.action} request rejected.",
            message=f"Dear {change.maker.full_name}, Your edir penalty {change.action.lower()} request was rejected by {checker.full_name} with reason {reason}. ",
            reference_id = change.id,
            notification_type="Penalty",
        )
        audit_log(
            action="REJECT_PENALTY",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return Response({"message": "Rejected successfully"},status=status.HTTP_200_OK)
    except PenaltyConfigurationChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="REJECT_PENALTY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def cancel_penality(request, id):
    try:
        change = PenaltyConfigurationChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # edir = change.edir
        change.status = "CANCELLED"
        change.checker = checker
        change.approved_at = timezone.now()
        change.save()
        create_notification(
            user=change.maker,
            title=f"Penality {change.action} request cancelled.",
            message=f"Dear {change.maker.full_name}, Your edir penalty {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Penalty",
        )
        audit_log(
            action="CANCEL_PENALTY",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return Response(
            {"message": "Edir request Cancelled successfully"},status=status.HTTP_200_OK)
    except PenaltyConfigurationChangeRequest.DoesNotExist:
        return Response({"error": "Change request not found"},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="CANCEL_PENALTY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()
                        }
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )



@api_view(['POST'])
def add_bank(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        bank_request = BankChangeRequest.objects.create(
            edir=edir,
            action="CREATE",
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="ADD_BANK_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "request_id": bank_request.id,
                "maker_id": maker.id
            },
        )
        return Response({'message': 'bank added by admin'}, status=status.HTTP_201_CREATED)

    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="ADD_BANK_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def edir_active_bank_list(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        bank = Bank.objects.filter(edir=edir, status="Active")
        
        serializer = BankWithEdirSerializer(bank, many=True)
        return Response(serializer.data)
    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_BANK_LISTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "fetcher_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_bank_transactions(request, bank_id):
    try:
        bank = Bank.objects.get(id=bank_id)
        deposits = (
            Deposit.objects
            .filter(bank=bank, payment_status__in=["Paid", "PAID"])
            .annotate(total_amount=Sum("transactions__amount",
                                       filter=~Q(transactions__payment_status__in=["REVERSED","Disabled",]),))
            .filter(total_amount__isnull=False)
            .order_by("-created_at")
        )
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(deposits, request)
        serializer = SimpleDepositSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except Bank.DoesNotExist:
        return Response({'error': 'Bank not found'},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_BANK_TRANSACTIONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"bank_id": bank_id,
                        "fetcher_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Bank not found or failed to fetch bank transactions'},
            status=status.HTTP_404_NOT_FOUND
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def bank_detail(request, bank_id):
    try:
        bank = Bank.objects.get(id=bank_id)
        serializer = BankWithEdirSerializer(bank)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Bank.DoesNotExist:
        return Response({"detail": "Bank not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="BANK_DETAIL",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"bank_id": bank_id,
                        "fetcher_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'failed to fetch bank details'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_bank(request, bank_id):
    try:
        bank = Bank.objects.get(id=bank_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=bank.edir,
            status="Active"
        ).only("id").first()
        BankChangeRequest.objects.create(
            bank=bank,
            edir=bank.edir,
            action="UPDATE",
            old_value= model_to_json(bank, exclude=["updated_date"]), 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_BANK_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "maker_id":maker.id,
                "bank_id": bank.id
            },
        )
        return Response({"message": "Bank update request recorded successfully"}, status=status.HTTP_200_OK)
    except Bank.DoesNotExist:
        return Response({"error": "Bank not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_BANK_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"bank_id": bank_id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def deactivate_bank(request, bank_id):
    try:
        bank = Bank.objects.get(id=bank_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=bank.edir,
            status="Active"
        ).only("id").first()
        BankChangeRequest.objects.create(
            bank=bank,
            edir=bank.edir,
            action="DISABLE",
            old_value= model_to_json(bank, exclude=["updated_date"]), 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="DEACTIVATE_BANK_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "maker_id":maker.id,
                "bank_id": bank.id
            },
        )
        return JsonResponse({"message": "Bank deactivation request recorded successfully"}, status=200)
    except Bank.DoesNotExist:
        return Response({"error": "Bank not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DEACTIVATE_BANK_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"bank_id": bank.id,
                        "maker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_bank (request, id):
    try:
        change = BankChangeRequest.objects.get(id=id)
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        edir = change.edir
        bank = None
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        account_name = new.get("account_name")
        account_number = new.get("account_number")
        bank_name = new.get("bank_name")
        if change.action == "CREATE":
            bank = Bank.objects.create(
                edir = edir,
                account_name=account_name,
                bank_name=bank_name,
                account_number=account_number,
                status = "Active", 
                created_date=timezone.now()
            )
            bank.save()
            change.bank = bank
        elif change.action == "UPDATE":
            bank = change.bank
            bank.account_name = account_name
            bank.account_number = account_number
            bank.bank_name = bank_name
            bank.updated_date = timezone.now()
            bank.save()
        elif change.action == "DISABLE":
             bank = change.bank
             bank.status = "Not Active"
             bank.updated_date = timezone.now()
             bank.save()
        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"Bank {change.action} request Approved.".upper(),
            message=f"Dear {change.maker.full_name}, Your bank {bank.bank_name} {change.action.lower()} request was approved by {checker.full_name}. ",
            reference_id = change.id,
            notification_type="Bank",
        )
        audit_log(
            action=f"APPROVE_{change.action}_BANK",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                    "bank_id": bank.id,
                    "bank_request_id": id,
                    "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Bank request aproved successfully"}, status=200)
    except BankChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Bank request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="APPROVE_BANK_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_bank (request, id):
    try:
        change = BankChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        edir = change.edir
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment = reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"Bank {change.action} request Rejected".upper(),
            message=f"Dear {change.maker.full_name}, Your bank {change.action.lower()} request was rejected by {checker.full_name} with reason {reason}. ",
            reference_id = change.id,
            notification_type="Bank",
        )
        audit_log(
            action="REJECT_BANK_REQUEST",
            request=request,
            status="SUCCESS",
            extra_data={
                "bank_request_id": id,
                "checker_id": checker.id
            },
        )
        return JsonResponse({"message": "Bank account creation request rejected successfully"}, status=200)
    except BankChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Bank request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_BANK_REQUEST",
            request=request,
            status="FAILED",
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e)}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_bank (request, id):
    try:
        change = BankChangeRequest.objects.get(id=id)
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        edir = change.edir
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"Bank {change.action} request cancelled.".upper(),
            message=f"Dear {change.maker.full_name}, Your bank {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Bank",
        )
        audit_log(
            action="CANCEL_BANK_REQUEST",
            request=request,
            status="SUCCESS",
            request_data = request.data,
            extra_data={
                "bank_request_id": id,
                "checker_id": checker.id
            },
        )
        return JsonResponse({"message": "Bank account request cancelled successfully"}, status=200)
    except BankChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Bank reques is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_BANK_REQUEST",
            request=request,
            status="FAILED",
            request_data = request.data,
            extra_data={"request_id": id,
                        "checker_user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_edir_expenses(request, edir_id):
    try:
        expenses = Fee.objects.filter(
                fee_type="Expense",
                edir_id=edir_id,
                status="Active"
            ).order_by("-id")
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(expenses, request)
        serializer = ExpenseDetailSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_EDIR_EXPENSES",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch expenses list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_edir_expense_requests(request, edir_id):
    try:
        expense_request = ExpenseChangeRequest.objects.filter(edir_id=edir_id, status="PENDING")
        serializer = ExpenseChangeRequestSerializer(expense_request, many=True)

        return Response(serializer.data, status=200)
    except Exception as e:
        audit_log(
            action="FETCH_EXPENSE_REQUESTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch expenses list"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_expense_detail(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        serializer = ExpenseDetailSerializer(fee)

        return Response(serializer.data,status=200)
    except Fee.DoesNotExist:
        return JsonResponse({"error": "Fee is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="FETCH_EXPENSE_DETAIL",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Fee not found or failed to fetch expense details'},
            status=status.HTTP_404_NOT_FOUND
        )

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_expense(request, edir_id):
    try:
        data = request.data
        bank = Bank.objects.filter(
            id=data.get("bank"),
        ).first()
        
        if bank and int(bank.amount) < int(data.get("amount", 0)):
            return Response({"amount": "The expense amount exceeds the available balance."}, status=status.HTTP_400_BAD_REQUEST)
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        expense_request = ExpenseChangeRequest.objects.create(
            edir=edir,
            action="CREATE",
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="ADD_EXPENSE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "request_id": expense_request.id,
                "maker_user_id": maker.id
            }
        )
        return Response(request.data, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return JsonResponse({"error": "Edir is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="ADD_EXPENSE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_expense(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        serializer = ExpenseDetailSerializer(fee)
        expense_request = ExpenseChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="UPDATE",
            old_value= serializer.data, 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_EXPENSE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "fee_id": fee_id,
                "request_id": expense_request.id,
                "maker_user_id": maker.id
            }
        )
        return Response(FeeSerializer(fee).data, status=status.HTTP_201_CREATED)
    except Fee.DoesNotExist:
        return Response({"error": "Expense not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_EXPENSE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def disable_expense(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        serializer = ExpenseDetailSerializer(fee)
        ExpenseChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="DISABLE",
            old_value= serializer.data, 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="DISABLE_EXPENSE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "fee_id": fee_id,
                "maker_user_id": maker.id
            }
        )
        return JsonResponse({"message": "Expense deactivation request recorded successfully",}, status=200)
    except Fee.DoesNotExist:
        return Response({"error": "Bank not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DISABLE_EXPENSE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_expense (request, id):
    try:
        change = ExpenseChangeRequest.objects.get(id=id)
        edir = change.edir
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        category=new.get("category")
        amount=int(new.get("amount")) if new.get("amount") else 0
        supported_member_id=new.get("supported_member") if new.get("supported_member") else None
        bank_id = new.get("bank") if new.get("bank") else None
        payment_method = new.get("method")
        bank = Bank.objects.get(id=bank_id) if bank_id else None

        supported_member = None
        if supported_member_id and (category == "Funeral Contribution" or category == "Sickness Support"):
            supported_member = EdirUser.objects.get(id=supported_member_id)
        else:
            supported_member = None
        
        if change.action == "CREATE":
            if bank and int(bank.amount) < amount:
                return Response({"error": f"Insufficient balance. Available: {bank.amount}, Required: {amount}"}, status=status.HTTP_400_BAD_REQUEST)
            # 1. create expense
            expense = Fee.objects.create(
                edir=edir,
                category=category,
                supported_member = supported_member,
                payment_date = new.get("payment_date"),
                name=new.get("name"),
                reason=new.get("reason"),
                amount=amount,
                status="Active",
                fee_type="Expense", 
            )
            # 2. create deposit
            deposit = Deposit.objects.create(
                transaction_type="WITHDRAW",
                payment_method= payment_method,
                bank_id=bank_id,
                # image=image,
                maker = change.maker,
                checker=checker,
            )
            # 3. create transaction
            trx = Transaction.objects.create(
                transaction_type="WITHDRAW",
                amount=amount,
                payment_method= payment_method,
                deposit=deposit,
                user= supported_member if supported_member else None,
                edir=edir,
                payment_status="Paid"
            )
            # 4. create transaction change request
            trxRequest = TransactionChangeRequest.objects.create(
                edir=edir,
                user = supported_member if supported_member else None,
                trx =trx,
                action="CREATE",
                new_value=new,
                maker=change.maker,
                status="APPROVED",
                )
            # 5. create fee assignment
            FeeAssignment.objects.create(
                fee=expense, 
                user=supported_member, 
                transaction=trx)
            # 6. update bank balance
            if bank_id:
                bank = Bank.objects.get(id=bank_id)
                bank.amount = bank.amount - amount
                bank.updated_at = timezone.now()
                bank.save()
            create_notification(
                user=change.maker,
                title=f"Create expense request Approved.",
                message=f"Dear {change.maker.full_name}, Your expense {category} create request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Expense",
            )
            audit_log(
                action="APPROVE_CREATE_EXPENSE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "expense_id": expense.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "UPDATE":
            fee_assign = FeeAssignment.objects.select_related('transaction__deposit__bank').filter(fee=change.fee).first()
            amount_difference = amount - int(fee_assign.transaction.amount if fee_assign and fee_assign.transaction else 0)

            if bank and int(bank.amount) < int(amount_difference):
                return Response(
                    {"error": f"Insufficient balance. Available: {bank.amount}, Required: {amount_difference}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            # 1. update expense
            expense=change.fee
            expense.category = category
            expense.name = new.get("name")
            expense.supported_member = supported_member
            expense.amount = amount
            expense.payment_date = new.get("payment_date")
            expense.reason = new.get("reason")
            expense.save()
            # 2. create new deposit
            deposit = Deposit.objects.create(
                transaction_type="WITHDRAW",
                payment_method= payment_method,
                bank_id=bank_id,
                # image=image,
                maker = change.maker,
                checker=checker,
            )
            # 3. create new transaction
            trx = Transaction.objects.create(
                transaction_type="WITHDRAW",
                amount=amount,
                payment_method=payment_method,
                deposit=deposit,
                user= supported_member if supported_member else None,
                edir=edir,
                payment_status="Paid"
            )
            # 4. create new transaction request
            trx_data = model_to_dict(trx, exclude=["updated_at", "created_at"])
            trxRequest = TransactionChangeRequest.objects.create(
                edir=edir,
                user = supported_member if supported_member else None,
                trx =trx,
                action="UPDATE",
                new_value=json.loads(json.dumps(trx_data, cls=DjangoJSONEncoder)),
                maker=change.maker,
                status="APPROVED",
                )
            # 5. update previous transaction as reversed 
            if fee_assign and fee_assign.transaction:
                prev_trx = fee_assign.transaction
                prev_trx.payment_status = "REVERSED"
                prev_trx.updated_at = timezone.now()
                prev_trx.save()
            # 6. update fee assignment with new transaction
            if fee_assign:
                fee_assign.transaction = trx
                fee_assign.user=supported_member if supported_member else None
                fee_assign.updated_date = timezone.now()
                fee_assign.save()
            # 7. update bank balance with reversed amount
            if fee_assign and fee_assign.transaction and fee_assign.transaction.deposit and fee_assign.transaction.deposit.bank:
                bank.amount = bank.amount + int(fee_assign.transaction.amount)  
                bank.updated_at = timezone.now()
                bank.save()
            # 8. update bank balance with new amount
            if bank_id:
                bank = Bank.objects.get(id=bank_id)
                bank.amount = bank.amount - amount 
                bank.updated_at = timezone.now()
                bank.save()
            create_notification(
                user=change.maker,
                title=f"Update expense request Approved.",
                message=f"Dear {change.maker.full_name}, Your expense {expense.category} update request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Expense",
            )
            audit_log(
                action="APPROVE_UPDATE_EXPENSE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "expense_id": expense.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "DISABLE":
            fee_assign = FeeAssignment.objects.select_related('transaction__deposit__bank').filter(fee=change.fee).first()
            bank = fee_assign.transaction.deposit.bank if fee_assign.transaction and fee_assign.transaction.deposit  else None
            prev_trx = None
            # 1. update previous transaction as disabled
            if fee_assign and fee_assign.transaction:
                prev_trx = fee_assign.transaction
                prev_trx.payment_status = "DISABLED"
                prev_trx.updated_at = timezone.now()
                prev_trx.save()
            # 2. update bank balance with reversed amount
            if bank:
                bank.amount = bank.amount + int(prev_trx.amount) if prev_trx else bank.amount
                bank.updated_at = timezone.now()
                bank.save()
            # 3. update the status of expense
            expense=change.fee
            expense.status = "Not Active"
            expense.updated_date = timezone.now()
            expense.save()
            change.comment = new.get("reason") 
            create_notification(
                user=change.maker,
                title=f"Disable expense request Approved.",
                message=f"Dear {change.maker.full_name}, Your expense {expense.category} disable request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Expense",
            )
            audit_log(
                action="APPROVE_DEACTIVATE_EXPENSE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "expense_id": expense.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        change.fee = expense
        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        return JsonResponse({"message": "Expense request approved successfully",}, status=200)
    except ExpenseChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Expense request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action=f"APPROVE_{change.action}_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_expense (request, id):
    try:
        change = ExpenseChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} expense request rejected.".upper(),
            message=f"Dear {change.maker.full_name}, Your expense {change.action.lower()} request was rejected by {checker.full_name} with reason {reason}. ",
            reference_id = change.id,
            notification_type="Expense",
        )
        audit_log(
            action="REJECT_EXPENSE",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "reason": reason,
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Expense request rejected successfully"}, status=200)
    except ExpenseChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Expense change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_EXPENSE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_expense (request, id):
    try:
        change = ExpenseChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} expense request cancelled.".upper(),
            message=f"Dear {change.maker.full_name}, Your expense {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Expense",
        )
        audit_log(
            action="CANCEL_EXPENSE",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Expense request cancelled successfully"}, status=200)
    except ExpenseChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Expense change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_EXPENSE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_edir_incomes(request, edir_id):
    try:
        incomes = Fee.objects.filter(
                fee_type="Income",
                edir_id=edir_id,
                status="Active"  
            ).order_by("-id")
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(incomes, request)
        serializer = FeeDetailSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_INCOMES",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch daily edir incomes list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_income_requests_and_undeposited(request, edir_id):
    try:
        undeposited_trxs = (
            Transaction.objects.filter(
                payment_method="CASH",
                edir_id=edir_id,
                deposit__isnull=True
            )
            .prefetch_related("feeassignment_trx__fee")
            .order_by("-id")
        )
        serializer = UndepositedTransactionSerializer(undeposited_trxs, many=True)
        
        incomeRequest = IncomeChangeRequest.objects.filter(edir_id=edir_id, status="PENDING")
        income_request_serializer = ExpenseChangeRequestSerializer(incomeRequest, many=True)
        return Response({"undeposited": serializer.data, "income_requests": income_request_serializer.data}, status=200)
    except Exception as e:
        audit_log(
            action="GET_DEPOSIT_TRANSACTION",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch daily edir incomes list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_income_detail(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        serializer = IncomeDetailSerializer(fee)
        return Response( serializer.data,  status=200 )
    except Exception as e:
        audit_log(
            action="GET_DEPOSIT_TRANSACTION",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Fee not found or failed to fetch income details'},
            status=status.HTTP_404_NOT_FOUND
        )
    
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_income(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        IncomeChangeRequest.objects.create(
            edir=edir,
            action="CREATE",
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="ADD_INCOME",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "maker_user_id": maker.id
            }
        )
        return Response(request.data, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return Response({"error": "Edir is not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="ADD_INCOME",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_income(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        serializer = IncomeDetailSerializer(fee)
        IncomeChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="UPDATE",
            old_value= serializer.data, 
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_INCOME_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "fee_id": fee_id,
                "maker_user_id": maker.id
            }
        )
        return Response(FeeSerializer(fee).data, status=status.HTTP_201_CREATED)
    except Fee.DoesNotExist:
        return Response({"error": "Income fee not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_INCOME_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def disable_income(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        serializer = ExpenseDetailSerializer(fee)
        IncomeChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="DISABLE",
            old_value= serializer.data, 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="DEACTIVATE_INCOME_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "fee_id": fee_id,
                "maker_user_id": maker.id
            }
        )
        return JsonResponse({"message": "Income deactivation request recorded successfully"}, status=200)
    except Fee.DoesNotExist:
        return Response({"error": "Income not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DEACTiVATE_INCOME_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e)}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_income (request, id):
    try:
        change = IncomeChangeRequest.objects.get(id=id)
        edir = change.edir
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        fee_assign = FeeAssignment.objects.select_related('transaction__deposit__bank').filter(fee=change.fee).first() 
        prev_trx = None
        category=new.get("category")
        amount=int(new.get("amount")) if new.get("amount") else 0
        bank_id = new.get("bank") if new.get("bank") else None
        supported_member_id=new.get("supported_member")
        payment_method = new.get("method")

        supported_member = None
        if supported_member_id and (category == "Donation Contribution"):
            supported_member = EdirUser.objects.get(id=supported_member_id)
        else:
            supported_member = None
        
        if change.action == "CREATE":
            # 1. create Fee
            income = Fee.objects.create(
                edir=edir,
                category=category,
                supported_member = supported_member,
                payment_date = new.get("payment_date"),
                name=new.get("name"),
                reason=new.get("reason"),
                amount=amount,
                status="Active",
                fee_type="Income", 
            )
            # 2. create deposit
            deposit = Deposit.objects.create(
                transaction_type="PAYMENT",
                payment_method= payment_method,
                bank_id=bank_id,
                # image=image,
                maker=change.maker,
                checker=checker,
            )
            # 3. create transaction
            trx = Transaction.objects.create(
                transaction_type="PAYMENT",
                amount=amount,
                payment_method=payment_method,
                deposit=deposit,
                # image=image,
                user= supported_member if supported_member else None,
                edir=edir,
                payment_status="Paid"
            )
            # 4. create transaction request
            trxRequest = TransactionChangeRequest.objects.create(
                edir=edir,
                user = supported_member if supported_member else None,
                trx =trx,
                action="CREATE",
                new_value=new,
                maker=change.maker,
                status="APPROVED",
                )
            # 5. create fee assignment 
            FeeAssignment.objects.create(
                fee=income, 
                user=supported_member if supported_member else None,
                transaction=trx)
            # 6. deposit to the bank account
            if bank_id:
                bank = Bank.objects.get(id=bank_id)
                bank.amount = bank.amount + amount
                bank.updated_at = timezone.now()
                bank.save()
            create_notification(
                user=change.maker,
                title=f"Create income request Approved.",
                message=f"Dear {change.maker.full_name}, Your income {category} create request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Income",
            )
            audit_log(
                action="APPROVE_CREATE_INCOME",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "UPDATE":
            income=change.fee
            # 1. update income fee
            income.category = category
            income.name = new.get("name")
            income.supported_member = supported_member
            income.amount = amount
            income.payment_date = new.get("payment_date")
            income.reason = new.get("reason")
            income.save()
            # 2. create deposit
            deposit = Deposit.objects.create(
                transaction_type="PAYMENT",
                payment_method= payment_method,
                bank_id=bank_id,
                # image=image,
                checker=checker,
                maker=change.maker,
            )
            # 3. craete transaction
            trx = Transaction.objects.create(
                transaction_type="PAYMENT",
                amount=amount,
                payment_method=payment_method,
                edir=edir,
                user=supported_member if supported_member else None,
                payment_status="PAID",
                deposit = deposit 
            )
            # 4. create transaction
            trx_data = model_to_dict(trx, exclude=["updated_at", "created_at, "])
            trxRequest = TransactionChangeRequest.objects.create(
                edir=edir,
                user = supported_member if supported_member else None,
                trx =trx,
                action="UPDATE",
                new_value= json.loads(json.dumps(trx_data, cls=DjangoJSONEncoder)),
                maker=change.maker,
                status="APPROVED",
                )
            # 5. update previous transaction as reversed
            if fee_assign: 
                prev_trx = fee_assign.transaction
                prev_trx.payment_status="REVERSED"
                prev_trx.updated_at = timezone.now()
                prev_trx.save()
            # 6. update fee assignment 
            if fee_assign:
                fee_assign.transaction = trx
                fee_assign.user=supported_member if supported_member else None
                fee_assign.updated_at = timezone.now()
                fee_assign.save()
            # 7. update bank account balance with previous value
            if fee_assign and fee_assign.transaction and fee_assign.transaction.deposit and fee_assign.transaction.deposit.bank:
                bank.amount = bank.amount - int(fee_assign.transaction.amount)  
                bank.updated_at = timezone.now()
                bank.save()
            # 8. update bank account balance with new value
            if bank_id:
                bank = Bank.objects.get(id=bank_id)
                bank.amount = bank.amount  + amount 
                bank.updated_at = timezone.now()
                bank.save()
            create_notification(
                user=change.maker,
                title=f"Update income request Approved.",
                message=f"Dear {change.maker.full_name}, Your income {income.category} {change.action.lower()} request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Income",
            )
            audit_log(
                action="APPROVE_UPDATE_INCOME",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "DISABLE": 
            fee_assign = FeeAssignment.objects.select_related('transaction__deposit__bank').filter(fee=change.fee).first()
            bank = fee_assign.transaction.deposit.bank if fee_assign.transaction and fee_assign.transaction.deposit  else None
               
            if bank and int(bank.amount) < fee_assign.transaction.amount if fee_assign and fee_assign.transaction else 0:
                return Response(
                    {"error": f"Insufficient balance. Available: {bank.amount}, Required: {fee_assign.transaction.amount}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            income=change.fee
            # 1. update the income
            income.status = "Not Active"
            income.updated_date = timezone.now()
            income.save()
            # 2. update the transaction status
            if fee_assign:
                prev_trx = fee_assign.transaction
                prev_trx.payment_status="DISABLED"
                prev_trx.updated_at = timezone.now()
                prev_trx.save()
            # 3. update bank account balance
            if bank:
                bank.amount = bank.amount - int(prev_trx.amount)  if prev_trx else bank.amount 
                bank.updated_at = timezone.now()
                bank.save()
            create_notification(
                user=change.maker,
                title=f"Disable income request Approved.",
                message=f"Dear {change.maker.full_name}, Your income {income.category} disable request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Income",
            )
            audit_log(
                action="APPROVE_DEACTIVATE_INCOME",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
            change.comment = new.get("reason")
        change.fee = income
        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        return JsonResponse({"message": "Income request approved successfully",}, status=200)
    except IncomeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Income change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="APPROVE_INCOME",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_income (request, id):
    try:
        change = IncomeChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} income request rejected.".upper(),
            message=f"Dear {change.maker.full_name}, Your income {change.action.lower()} request was rejected by {checker.full_name} with reason {reason}. ",
            reference_id = change.id,
            notification_type="Income",
        )
        audit_log(
            action="REJECT_INCOME",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "reason": reason,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Income request rejected successfully",}, status=200)
    except IncomeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Income change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_INCOME",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_income (request, id):
    try:
        change = IncomeChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} income request cancelled.".upper(),
            message=f"Dear {change.maker.full_name}, Your income {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Income",
        )
        audit_log(
                action="CANCEL_INCOME",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        return JsonResponse({"message": "Income request cancelled successfully",}, status=200)
    except IncomeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Income change request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_INCOME",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_edir_fees(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        fees =  Fee.objects.filter(
                edir=edir,
                status="Active",
                fee_type="Fee",
            ).order_by("-id")
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(fees, request)
        serializer = FeeDetailSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_FEES",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch edir fees list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_edir_fee_requests(request, edir_id):
    try:
        feeRequest = FeeChangeRequest.objects.filter(edir_id=edir_id, status="PENDING")
        serializer = FeeChangeRequestSerializer(feeRequest, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    except Exception as e:
        audit_log(
            action="FETCH_FEE_REQUESTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch payment requests"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_fee_detail(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        serializer = FeeDetailSerializer(fee)

        return Response( serializer.data, status=200)
    except Fee.DoesNotExist:
        return Response({"error": "Fee not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_FEE_DETAILS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Fee not found or failed to fetch fee details'},
            status=status.HTTP_404_NOT_FOUND
        )
    
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_fee_request_detail(request, id):
    try:
        fee_request = FeeChangeRequest.objects.get(id=id)
        serializer = FeeChangeRequestSerializer(fee_request)

        return Response(serializer.data, status=200)
    except FeeChangeRequest.DoesNotExist:
        return Response({"error": "Fee not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Fee request not found or failed to fetch fee request details'},
            status=status.HTTP_404_NOT_FOUND
        )

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_fee(request, edir_id):
    data = request.data
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        category = data.get("category")
        fee_name = data.get("name")
        if category == "Monthly Fee":
            exists = Fee.objects.filter(
                edir=edir,
                category="Monthly Fee",
                name=fee_name,
                status="Active",
            ).exists()
            if exists:
                return Response(
                    {"month_year": "This monthly fee already exists."},
                    status=status.HTTP_400_BAD_REQUEST,
                )        
        fee_request = FeeChangeRequest.objects.create(
            edir=edir,
            action="CREATE",
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="CREATE_FEE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "request_id": fee_request.id,
                "maker_user_id": maker.id
            }
        )
        return Response(request.data, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="CREATE_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc(),}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def update_fee(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        old_value = model_to_dict(fee, exclude=["updated_date"])
        if old_value.get("payment_date"):
            old_value["payment_date"] = old_value["payment_date"].isoformat()

        if old_value.get("created_date"):
            old_value["created_date"] = old_value["created_date"].isoformat()

        assigned_users = FeeAssignment.objects.filter(fee=fee).values_list("user_id", flat=True)

        old_value["users"] = list(assigned_users)
        fee_request = FeeChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="UPDATE",
            old_value= old_value,
            new_value=request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="UPDATE_FEE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": fee.edir.id,
                "fee_id": fee_id,
                "request_id": fee_request.id,
                "maker_user_id": maker.id
            }
        )
        return Response(FeeSerializer(fee).data, status=status.HTTP_201_CREATED)
    except Fee.DoesNotExist:
        return Response({"error": "Fee not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc(),}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def disable_fee(request, fee_id):
    try:
        fee = Fee.objects.get(id=fee_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=fee.edir,
            status="Active"
        ).only("id").first()
        old_value = model_to_dict(fee, exclude=["updated_date"])
        if old_value.get("payment_date"):
            old_value["payment_date"] = old_value["payment_date"].isoformat()

        if old_value.get("created_date"):
            old_value["created_date"] = old_value["created_date"].isoformat()

        assigned_users = FeeAssignment.objects.filter(fee=fee).values_list("user_id", flat=True)
        old_value["users"] = list(assigned_users)

        request = FeeChangeRequest.objects.create(
            fee=fee,
            edir=fee.edir,
            action="DISABLE",
            old_value= old_value, 
            new_value= request.data,
            maker=maker,
            status="PENDING",
        )
        audit_log(
            action="DISABLE_FEE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": fee.edir.id,
                "fee_id": fee_id,
                "request_id": request.id,
                "maker_user_id": maker.id
            }
        )
        return JsonResponse({"message": "Fee deactivation request recorded successfully"}, status=200)
    except Fee.DoesNotExist:
        return Response({"error": "Bank not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DISABLE_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"fee_id": fee_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def approve_fee (request, id):
    try:
        change = FeeChangeRequest.objects.get(id=id)
        edir = change.edir
        new = change.new_value
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        category = new.get("category")
        fee_name = new.get("name")
        supported_member_id = new.get("supported_member")

        supported_member = None
        if supported_member_id and (category == "Funeral Contribution" or category == "Sickness Support"):
            supported_member = EdirUser.objects.get(id=supported_member_id)
        else:
            supported_member = None
        
        if change.action == "CREATE":
            if category == "Monthly Fee":
                exists = Fee.objects.filter(
                    edir=edir,
                    category="Monthly Fee",
                    name=fee_name,
                    status="Active",
                ).exists()
                if exists:
                    return Response(
                        {
                            "month_year": "This monthly fee already exists.",
                            "error": "This monthly fee already exists."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            fee = Fee.objects.create(
                edir=edir,
                category=category,
                name=fee_name,
                supported_member = supported_member,
                reason=new.get("reason"),
                amount=new.get("amount"),
                payment_date=new.get("payment_date"),
            )
            change.fee =fee
            user_ids = new.get("users", [])
            for uid in user_ids:
                user = EdirUser.objects.get(id=uid)
                if supported_member and user == supported_member:
                    continue
                else:
                    FeeAssignment.objects.create(fee=fee, user=user)#, maker = request.user
            create_notification(
                user=change.maker,
                title=f"Create fee request Approved.".upper(),
                message=f"Dear {change.maker.full_name}, Your fee {category} create request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Fee",
            )
            audit_log(
                action="APPROVE_CREATE_FEE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "edir_id": fee.edir.id,
                    "fee_id": fee.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "UPDATE":
            fee=change.fee
            if category == "Monthly Fee":
                exists = Fee.objects.filter(
                    edir=edir,
                    category="Monthly Fee",
                    name=fee_name,
                    status="Active",
                ).exclude(id=fee.id).exists()
                if exists:
                    return Response(
                        {
                            "month_year": "This monthly fee already exists.",
                            "error": "This monthly fee already exists."
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            fee.category = new.get("category", fee.category)
            fee.name = new.get("name", fee.name)
            fee.reason = new.get("reason", fee.reason)
            fee.amount = new.get("amount", fee.amount)
            fee.payment_date = new.get("payment_date", fee.payment_date)
            fee.supported_member = supported_member
            fee.save()

            user_ids = new.get("users", [])
            existing_assignments = FeeAssignment.objects.filter(fee=fee)
            for fee_assign in existing_assignments:
                if str(fee_assign.user.id) not in user_ids:
                    fee_assign.status = "Disabled" #?????
                    fee_assign.updated_date = timezone.now()
                    fee_assign.save()

            for uid in user_ids:
                try:
                    user = EdirUser.objects.get(id=uid)
                    existing_assignment = FeeAssignment.objects.filter(fee=fee, user=user, status="Active").exists()
                    if not existing_assignment:
                        if str(uid) == str(supported_member_id):
                            continue
                        else:
                            FeeAssignment.objects.create(fee=fee, user=user)
                except EdirUser.DoesNotExist:
                    continue

            create_notification(
                user=change.maker,
                title=f"Update fee request Approved.".upper(),
                message=f"Dear {change.maker.full_name}, Your fee {fee.category} update request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Fee",
            )
            audit_log(
                action="APPROVE_UPDATE_FEE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "edir_id": fee.edir.id,
                    "fee_id": fee.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
        elif change.action == "DISABLE":
            fee=change.fee
            fee.status = "Not Active"
            fee.updated_date = timezone.now()
            fee.save()

            existing_assignments = FeeAssignment.objects.filter(fee=fee)
            for fee_assign in existing_assignments:
                fee_assign.status = "Disabled" 
                fee_assign.save()
            create_notification(
                user=change.maker,
                title=f"Disable fee request Approved.".upper(),
                message=f"Dear {change.maker.full_name}, Your fee {fee.category} disable request was approved by {checker.full_name}. ",
                reference_id = change.id,
                notification_type="Fee",
            )
            audit_log(
                action="APPROVE_DISABLE_FEE",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "edir_id": fee.edir.id,
                    "fee_id": fee.id,
                    "request_id": id,
                    "checker_user_id": checker.id
                }
            )
            change.comment = new.get("reason")
        change.fee = fee
        change.status = "APPROVED"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        return JsonResponse({"message": "Fee request approved successfully",}, status=200)
    except FeeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Fee request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="APPROVE_FEE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Fee approval failed due to Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )   

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_fee (request, id):
    try:
        change = FeeChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} fee request Rejected.".upper(),
            message=f"Dear {change.maker.full_name}, Your fee {change.action.lower()} request was rejected by {checker.full_name} with the reason: {reason}. ",
            reference_id = change.id,
            notification_type="Fee",
        )
        audit_log(
            action="REJECT_FEE",
            request=request,
            status="SUCCESS",
            extra_data={
                "request_id": id,
                "reason": reason,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Fee request rejected successfully"}, status=200)
    except FeeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Fee request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_FEE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_fee (request, id):
    try:
        change = FeeChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"{change.action} fee request Cancelled.".upper(),
            message=f"Dear {change.maker.full_name}, Your fee {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Fee",
        )
        audit_log(
            action="CANCEL_FEE",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Fee request cancelled successfully"}, status=200)
    except FeeChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Fee request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_FEE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_unpaid_fees(request, user_id):
    try:
        user = EdirUser.objects.get(id=user_id)
        pending_requests = FeeAssignmentTrxChangeRequest.objects.filter(
            fee_assignment=OuterRef("pk"),
            trx_change_request__status="PENDING"
        )
        unpaid_fees = (
            FeeAssignment.objects.filter(
                status="Active",
                user=user,
                transaction=None
            )
            .annotate(has_pending=Exists(pending_requests))
            .filter(has_pending=False)
            .order_by("-id")
            .select_related("fee")
        )
        calculation_date = timezone.localdate()
        data = []
        for assignment in unpaid_fees:
            # Get the Edir penalty configuration
            penalty_config = PenaltyConfiguration.objects.filter(
                edir=assignment.user.edir,
                enabled=True
            ).first()

            fee_amount = Decimal(str(assignment.fee.amount))

            result = calculate_penalty(
                penalty_config=penalty_config,
                fee_amount=fee_amount,
                due_date=assignment.fee.payment_date,
                calculation_date=calculation_date,
                outstanding_amount=fee_amount,
            )

            penalty = result["penalty"]
            total_payable = (
                fee_amount + penalty
            ).quantize(Decimal("0.01"))

            data.append({
                "assignment_id": assignment.id,
                "fee_id": assignment.fee.id,
                "fee_name": assignment.fee.name,
                "category": assignment.fee.category,
                "amount": str(fee_amount),
                "supported_member": (
                    {
                        "id": assignment.fee.supported_member.id,
                        "full_name": str(assignment.fee.supported_member.full_name),
                    }
                    if assignment.fee.supported_member
                    else None
                ),
                # Penalty information
                "penalty": str(penalty),
                "penalty_days": result["penalty_days"],
                "days_late": result["days_late"],
                "increment_count": result["increment_count"],

                # Final amount
                "total_amount": str(total_payable),
            })
        serializer = FeeAssignmentSerializer(unpaid_fees, many = True)
        return Response(data, status=status.HTTP_200_OK)
    except EdirUser.DoesNotExist:
        return JsonResponse({"error": "User is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="FETCH_UNPAID_FEE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "fetcher_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to unpaid fees list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_unpaid_fees_paginated(request, user_id):
    try:
        user = EdirUser.objects.get(id=user_id)
        pending_requests = FeeAssignmentTrxChangeRequest.objects.filter(
            fee_assignment=OuterRef("pk"),
            trx_change_request__status="PENDING"
        )
        unpaid_fees = (
            FeeAssignment.objects.filter(
                status="Active",
                user=user,
                transaction=None
            )
            .annotate(has_pending=Exists(pending_requests))
            .filter(has_pending=False)
            .order_by("-id")
            .select_related("fee")
        ).order_by("-id")
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(unpaid_fees, request)
        serializer = FeeAssignmentSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except EdirUser.DoesNotExist:
        return JsonResponse({"error": "User is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="FETCH_UNPAID_FEE_PAGINATED",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"user_id": user_id,
                        "fetcher_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to unpaid fees list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_paid_fees(request, ref):
    try:
        trx = Transaction.objects.select_related("deposit__bank").get(reference=ref)
        paid_fees = FeeAssignment.objects.select_related("fee").filter(transaction=trx)
        
        serializer = FeeAssignmentSerializer(paid_fees, many = True)
        return Response({
            "fees": serializer.data,
            "payment_method": trx.payment_method if trx else None,
            "bank": trx.deposit.bank.id if trx and trx.deposit and trx.deposit.bank else None,
            "image": request.build_absolute_uri(trx.deposit.image.url) if trx.deposit and trx.deposit.image else None
            }, status=status.HTTP_200_OK)
    except Transaction.DoesNotExist:
        return JsonResponse({"error": "Transaction is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="FETCH_PAID_FEE",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"trx_ref": ref,
                        "fetcher_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to get paid fees list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user_payments(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        payments = (
            Transaction.objects.filter(
                user=current_user,
                payment_status__in=["Paid","PAID"],
            )
            .annotate(
                fee_count=Count("feeassignment_trx", distinct=True)
            )
            .order_by("-created_at")
        )
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(payments, request)
        serializer = PaymentHistorySerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
    except EdirUser.DoesNotExist:
            return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_USER_PAYMENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch payments"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user_payment_requests(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        payment_request = TransactionChangeRequest.objects.filter(edir=current_user.edir, 
                                                                  user= current_user, 
                                                                  status="PENDING")
        serializer = PaymentChangeRequestSerializer(payment_request, 
                                                    many=True, 
                                                    context={'request': request})

        return Response(serializer.data, status=status.HTTP_200_OK)

    except Exception as e:
        audit_log(
            action="FETCH_PAYMENT_REQUESTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch payment requests"},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_payment_detail(request, ref):
    try:
        trx = (
            Transaction.objects
            .filter(reference=ref)
            .select_related("deposit")
            .prefetch_related("feeassignment_trx__fee")  
            .first()
        )
        serializer = TransactionSerializer(trx, context={"request": request})

        return Response(serializer.data, status=status.HTTP_200_OK)

    except Exception as e:
        audit_log(
            action="FETCH_PAYMENT_DETAILSS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"trx_ref": ref,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch payments"},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_deposit_detail(request, id):
    try:
        deposit = Deposit.objects.annotate(total_amount=Sum("transactions__amount")).get(id=id)
        trx = (
            Transaction.objects
            .filter(deposit_id=id)
            .prefetch_related("feeassignment_trx__fee")   
        )

        serializer = TransactionSerializer(trx, context={"request": request}, many=True)
        deposit_serializer = SimpleDepositSerializer(deposit)

        return Response({"trxs" : serializer.data, "deposit": deposit_serializer.data}, status=status.HTTP_200_OK)
    except Deposit.DoesNotExist:
        return Response({'error': 'Deposit not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_DEPOSIT_DETAILS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"deposit_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch payments"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_undeposited_trxs(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        undeposited_trxs = (
            Transaction.objects.filter(
                payment_method="CASH",
                edir=edir,
                deposit__isnull=True
            )
            .order_by("-id")
        )
        data = [
            {
                "id": a.id,
                "amount": a.amount,
                "user": {
                    "id": a.user.id,
                    "full_name": a.user.full_name,
                } if a.user else None,
                "payment_date": a.created_at.isoformat(),
            }
            for a in undeposited_trxs
        ]
        return Response(data, status=status.HTTP_200_OK)
    except Edir.DoesNotExist:
            return Response({'error': 'Edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_UNDEPOSIT_TRXS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch undeposited transactions list"},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def make_transfer(request, edir_id):
    fees_data = request.data.get("fees", "[]")
    fees_data = json.loads(fees_data)
    user_id = request.data.get("userId")
    ref= request.data.get("ref")
    data = {
        "fees": fees_data,
        "bank": request.data.get("bank"),
        "total_amount": request.data.get("total_amount"),
        "method": request.data.get("method"),
    }
    image = request.FILES.get("image")
    if image:
        data["image_name"] = image.name
    data.pop("image", None)
    
    trx = None
    try:
        edir = Edir.objects.get(id=edir_id)
        user = EdirUser.objects.get(id=user_id)
        trx = Transaction.objects.filter(reference=ref).first()
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        trx_request = TransactionChangeRequest.objects.create(
            edir=edir,
            user=user,
            trx=trx,
            action="CREATE",
            new_value=data,
            maker=maker,
            status="PENDING",
            image=image,
        )
        for fee in fees_data:
            fee_assignment = FeeAssignment.objects.filter(
                id=fee.get("assignment_id"),
                user=user,
                status="Active",
            ).first()

            if fee_assignment:
                FeeAssignmentTrxChangeRequest.objects.create(
                    fee_assignment=fee_assignment,
                    trx_change_request=trx_request,
                )
                fee_assignment.transaction_change_request = trx_request
                fee_assignment.save()
        audit_log(
            action="MAKE_TRANSFER",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "user_id": user_id,
                "maker_user_id": maker.id
            }
        )
        return Response({'message': 'transfer trx added by user'}, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except EdirUser.DoesNotExist:
        return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="MAKE_TRANSFER",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response({"error": "Internal server error"},status=500)
from decimal import Decimal
from django.db import transaction
from django.utils import timezone

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def admin_receive_cashes(request, edir_id):
    try:
        user_id = request.data.get("userId")
        total_amount = request.data.get("total_amount")
        method = request.data.get("method")
        fees_data = request.data.get("fees", [])

        if isinstance(fees_data, str):
            fees_data = json.loads(fees_data)

        if not isinstance(fees_data, list) or not fees_data:
            return Response(
                {"error": "Please select at least one fee."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            edir = Edir.objects.get(id=edir_id)

            member = EdirUser.objects.get(
                id=user_id,
                edir=edir,
                status="Active",
            )

            maker = EdirUser.objects.filter(
                user=request.user,
                edir=edir,
                status="Active",
                is_committee=True,
            ).first()

            if not maker:
                return Response(
                    {"error": "Active committee membership required."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Validate all assignments before creating the transaction.
            assignment_ids = [
                fee.get("assignment_id")
                for fee in fees_data
            ]

            if len(assignment_ids) != len(set(assignment_ids)):
                return Response(
                    {"error": "Duplicate fee assignments were submitted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            assignments = {}

            for assignment_id in assignment_ids:
                assignment = FeeAssignment.objects.select_for_update().filter(
                    id=assignment_id,
                    user=member,
                    fee__edir=edir,
                    status="Active",
                    transaction__isnull=True,
                ).first()

                if not assignment:
                    return Response(
                        {
                            "error": (
                                f"Fee assignment {assignment_id} was not found, "
                                "does not belong to this member, or has already "
                                "been paid/assigned to a transaction."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                assignments[str(assignment_id)] = assignment

            data = {
                "fees": fees_data,
                "bank": request.data.get("bank"),
                "total_amount": total_amount,
                "method": method,
            }

            trx = Transaction.objects.create(
                transaction_type="PAYMENT",
                amount=total_amount,
                payment_method=method,
                edir=edir,
                user=member,
                payment_status="Paid",
            )

            trx_request = TransactionChangeRequest.objects.create(
                edir=edir,
                user=member,
                trx=trx,
                action="CREATE",
                new_value=data,
                maker=maker,
                status="CREATED",
            )

            penalty_config = getattr(
                edir, "penalty_configuration", None
            )

            for fee in fees_data:
                assignment = assignments[str(fee["assignment_id"])]

                FeeAssignmentTrxChangeRequest.objects.create(
                    fee_assignment=assignment,
                    trx_change_request=trx_request,
                )

                assignment.transaction_change_request = trx_request
                assignment.transaction = trx
                assignment.updated_date = timezone.now()
                assignment.save(
                    update_fields=[
                        "transaction_change_request",
                        "transaction",
                        "updated_date",
                    ]
                )

                FeePenalty.objects.update_or_create(
                    fee_assignment=assignment,
                    defaults={
                        "calculation_type": (
                            penalty_config.calculation_type
                            if penalty_config
                            else ""
                        ),
                        "base_amount": Decimal(
                            str(fee.get("amount", "0"))
                        ),
                        "penalty_amount": Decimal(
                            str(fee.get("penalty", "0"))
                        ),
                        "days_late": int(fee.get("days_late", 0)),
                        "penalty_days": int(fee.get("penalty_days", 0)),
                        "increment_count": int(
                            fee.get("increment_count", 0)
                        ),
                    },
                )

        audit_log(
            action="ADMIN_RECEIVE_CASHES",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "member_id": member.id,
                "maker_user_id": maker.id,
            },
        )

        return Response(
            {"message": "Cash payment added by committee member."},
            status=status.HTTP_201_CREATED,
        )

    except Edir.DoesNotExist:
        return Response(
            {"error": "Edir not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    except EdirUser.DoesNotExist:
        return Response(
            {"error": "Edir member not found in this edir."},
            status=status.HTTP_404_NOT_FOUND,
        )

    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
        return Response(
            {"error": f"Invalid payment data: {str(e)}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    except Exception as e:
        audit_log(
            action="ADMIN_RECEIVE_CASHES",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "member_id": request.data.get("userId"),
                "error": str(e),
                "traceback": traceback.format_exc(),
            },
        )

        return Response(
            {"error": "Internal server error."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def deposit_payments(request, edir_id):
    total_amount = int(request.data.get("total_amount"))
    bank_id = request.data.get("bank")
    cashes_data = request.data.get("cashes", [])
    cashes_data = json.loads(cashes_data) if isinstance(cashes_data, str) else cashes_data
    data = {
        "cashes": cashes_data,
        "bank": request.data.get("bank"),
        "total_amount": request.data.get("total_amount"),
    }
    
    image = request.FILES.get("image")
    if image:
        data["image_name"] = image.name
    data.pop("image", None)
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()
        
        deposit = Deposit.objects.create(
            transaction_type="PAYMENT",
            payment_method="CASH",
            bank_id=bank_id,
            image=image,
            checker=maker,
        )
        # deposit_request = DepositChangeRequest.objects.create(
        #     edir=edir,
        #     deposit=deposit,
        #     action="CREATE",
        #     new_value=data,
        #     maker=maker,
        #     status="PAID",
        # )
        for cash_id in cashes_data:
            trx = Transaction.objects.get(id=cash_id)
            trx.updated_date = timezone.now()
            trx.deposit = deposit
            trx.save()
            
            trx_request = TransactionChangeRequest.objects.filter(trx_id=trx.id).last()
            trx_request.approved_date = timezone.now()
            trx_request.checker = maker
            trx_request.save()
        Bank.objects.filter(id=bank_id).update(
            amount=F("amount") + total_amount,
            updated_date=timezone.now()
        )
        audit_log(
            action="DEPOSIT_CASH_PAYMENTS",
            request=request,
            status="SUCCESS",
            extra_data={
                "edir_id": edir_id,
                "user_id": maker.id,
                "deposit_id": deposit.id,
                "maker_user_id": maker.id
            }
        )
        return Response({'message': 'cash deposited by committee member'}, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="DEPOSIT_CASH_PAYMENTS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "request_data": request.data}
        )
        return Response({"error": "Internal server error"},status=500,)

    
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def update_pay_fees(request, edir_id):
    fees_data = request.data.get("fees", "[]")
    fees_data = json.loads(fees_data)
    previous_values = request.data.get("previous_value")
    if previous_values:
        previous_values = json.loads(previous_values)
    user_id = request.data.get("userId")
    ref= request.data.get("ref")
    data = {
        "fees": fees_data,
        "bank": request.data.get("bank"),
        "total_amount": request.data.get("total_amount"),
        "method": request.data.get("method"),
    }
    image = request.FILES.get("image")
    if image:
        data["image_name"] = image.name
    data.pop("image", None)
    
    trx = None
    try:
        edir = Edir.objects.get(id=edir_id)
        user = EdirUser.objects.get(id=user_id)
        trx = Transaction.objects.filter(reference=ref).first()
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        trx_request = TransactionChangeRequest.objects.create(
            edir=edir,
            user=user,
            prev_trx=trx,
            action="UPDATE",
            old_value=previous_values,
            new_value=data,
            maker=maker,
            status="PENDING",
            image=image,
        )
        for fee in fees_data:
            fee_assignment = FeeAssignment.objects.filter(
                id=fee.get("assignment_id"),
                user=user,
                status="Active",
            ).first()

            if fee_assignment:
                FeeAssignmentTrxChangeRequest.objects.create(
                    fee_assignment=fee_assignment,
                    trx_change_request=trx_request,
                )
                fee_assignment.transaction_change_request = trx_request
                fee_assignment.save()
        
        audit_log(
            action="UPDATE_PAY_FEE_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "edir_id": edir_id,
                "user_id": user_id,
                "maker_user_id": maker.id
            }
        )
        return Response({'message': 'transfer trx updated by user'}, status=status.HTTP_201_CREATED)
    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_PAY_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {"error": "Internal server error"},
            status=500,
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def disable_payment(request, ref):
    try:
        trx = (
            Transaction.objects
            .filter(reference=ref)
            .select_related("deposit__bank")
            .prefetch_related("feeassignment_trx__fee")   
            .first()
        )
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=trx.edir,
            status="Active"
        ).only("id").first()
        data = {
            "fees": [
                str(a.fee.id)
                for a in trx.feeassignment_trx.all()   
            ],
            "bank": trx.deposit.bank.id if trx.deposit and trx.deposit.bank else None,
            "total_amount": trx.amount,
            "method": trx.payment_method,
        }

        trx_request = TransactionChangeRequest.objects.create(
            trx=trx,
            prev_trx=trx,
            user=trx.user,
            edir=trx.edir,
            action="DISABLE",
            old_value= data, 
            new_value= request.data,
            maker=maker,
            status="PENDING",
            image=trx.deposit.image if trx.deposit else None,
        )
        for fee in data["fees"]:
            fee_assignment = FeeAssignment.objects.filter(
                fee_id=fee,
                user=trx.user,
                status="Active",
            ).first()

            if fee_assignment:
                FeeAssignmentTrxChangeRequest.objects.create(
                    fee_assignment=fee_assignment,
                    trx_change_request=trx_request,
                )
                fee_assignment.transaction_change_request = trx_request
                fee_assignment.save()
        audit_log(
            action="DISABLE_PAYMENT_REQUEST",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "trx_ref": ref,
                "maker_user_id": maker.id
            }
        )
        return JsonResponse({"message": "Payment deactivation request recorded successfully"}, status=200)

    except Transaction.DoesNotExist:
        return Response({"error": "Transaction not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_PAY_FEE_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                        "trx_ref": ref,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response({'error': 'Internal server error'},status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def approve_payments(request, id):
    trx = None
    try:
        change = TransactionChangeRequest.objects.get(id=id)
        prev_trx = change.prev_trx
        new = change.new_value or {}
        old_value = change.old_value or {}
        edir = change.edir

        checker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).first()

        if not checker:
            return Response(
                {"error": "Unauthorized: Checker must be an active member of this Edir"},
                status=status.HTTP_403_FORBIDDEN
            )

        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Maker-Checker safety check
        if change.maker and checker.id == change.maker.id:
            return Response(
                {"error": "Maker-checker violation: You cannot approve your own request."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Check if this transaction is a loan repayment
        is_loan_repayment = new.get("type") == "LOAN_REPAYMENT"

        if change.action == "DISABLE": 
            bank_id = old_value.get("bank") or old_value.get("bank_id")
            total_amount = Decimal(str(old_value.get("total_amount", "0")))
            method = old_value.get("method")
            image = change.image
            old_fees_data = old_value.get("fees", "[]")

            if isinstance(old_fees_data, str):
                old_fee_ids = json.loads(old_fees_data)
            else:
                old_fee_ids = old_fees_data

            # 1. remove transaction data from fee assignments
            for fee_id in old_fee_ids:
                fee_assign = FeeAssignment.objects.filter(
                    id=fee_id.get("assignment_id"), user=change.user
                ).first()
                if fee_assign:
                    fee_assign.updated_date = timezone.now()
                    fee_assign.transaction = None
                    fee_assign.save()

            # 2. mark transaction as disabled
            if prev_trx:
                prev_trx.payment_status = "Disabled"
                prev_trx.updated_at = timezone.now()
                prev_trx.save()

            # 3. mark deposit as reversed if payment method was transfer
            if prev_trx and prev_trx.deposit and method == "TRANSFER":
                deposit = prev_trx.deposit 
                deposit.payment_status = "Disabled"
                deposit.updated_at = timezone.now()
                deposit.save()

            # 4. update bank amount
            if bank_id:
                bank = Bank.objects.filter(id=bank_id).first()
                if bank:
                    bank.amount = bank.amount - prev_trx.amount if prev_trx else bank.amount
                    bank.updated_at = timezone.now()
                    bank.save()

        else:  # CREATE or UPDATE
            deposit = None
            fees_data = new.get("fees", "[]")
            bank_id = new.get("bank") or new.get("bank_id")
            total_amount = Decimal(str(new.get("total_amount", "0")))
            method = new.get("method", "TRANSFER")
            image = change.image

            if isinstance(fees_data, str):
                fee_ids = json.loads(fees_data)
            else:
                fee_ids = fees_data

            bank = None
            if bank_id and str(bank_id).isdigit():
                bank = Bank.objects.filter(id=int(bank_id)).first()

            # 1. create deposit if method is transfer
            if bank and method == "TRANSFER":
                deposit = Deposit.objects.create(
                    transaction_type="PAYMENT",
                    payment_method=method,
                    bank=bank,
                    image=image,
                    maker=change.maker,
                    checker=checker,
                    payment_status="Paid"
                )

            # reuse deposit if method is cash and previous trx has deposit
            if prev_trx and method == "CASH":
                deposit = prev_trx.deposit if prev_trx else None

            # 2. create transaction
            trx = Transaction.objects.create(
                transaction_type="PAYMENT",
                amount=int(total_amount),
                payment_method=method,
                edir=edir,
                user=change.user,
                payment_status="PAID",
                deposit=deposit if deposit else None
            )

            if change.action == "UPDATE":    
                old_fees_data = change.old_value.get("fees", "[]")
                if isinstance(old_fees_data, str):
                    old_fee_ids = json.loads(old_fees_data)
                else:
                    old_fee_ids = old_fees_data

                for fee_id in old_fee_ids:
                    fee_assign = FeeAssignment.objects.filter(id=fee_id.get("assignment_id")).first()
                    if fee_assign:
                        fee_assign.updated_date = timezone.now()
                        fee_assign.transaction = None
                        fee_assign.save()

                for fee_id in fee_ids:
                    penalty_amount = Decimal(str(fee_id.get("penalty", "0")))
                    fee_assign = FeeAssignment.objects.filter(id=fee_id.get("assignment_id")).first()
                    if fee_assign:
                        fee_assign.updated_date = timezone.now()
                        fee_assign.transaction = trx
                        fee_assign.save()

                        FeePenalty.objects.update_or_create(
                            fee_assignment=fee_assign,
                            defaults={
                                "calculation_type": (
                                    edir.penalty_configuration.calculation_type
                                    if edir.penalty_configuration
                                    else ""
                                ),
                                "base_amount": Decimal(str(fee_id.get("amount", "0"))),
                                "penalty_amount": penalty_amount,
                                "days_late": fee_id.get("days_late", 0),
                                "penalty_days": fee_id.get("penalty_days", 0),
                                "increment_count": fee_id.get("increment_count", 0),
                            }
                        )

                if prev_trx:
                    prev_trx.payment_status = "REVERSED"
                    prev_trx.updated_at = timezone.now()
                    prev_trx.save()

                if prev_trx and prev_trx.deposit and method == "TRANSFER":
                    prev_deposit = prev_trx.deposit 
                    prev_deposit.payment_status = "REVERSED"
                    prev_deposit.updated_at = timezone.now()
                    prev_deposit.save()
                    
                if bank:
                    bank.amount = bank.amount - prev_trx.amount + int(total_amount) if prev_trx else bank.amount + int(total_amount)
                    bank.updated_at = timezone.now()
                    bank.save()

                change.trx = trx

            elif change.action == "CREATE":
                # ==============================================================
                # A. LOAN REPAYMENT APPROVAL LOGIC
                # ==============================================================
                if is_loan_repayment:
                    loan_id = new.get("loan_id")
                    loan = Loan.objects.filter(id=loan_id).first()

                    if loan:
                        # 1. Create FeeAssignment linking transaction to loan disbursement fee
                        if loan.fee:
                            FeeAssignment.objects.create(
                                fee=loan.fee,
                                user=loan.borrower,
                                transaction=trx
                            )

                        # 2. Split payment into interest and principal using live financials
                        financials = loan.get_live_financials(as_of=timezone.now())
                        accrued_interest = financials.get('accrued_interest_to_date', Decimal('0.00'))

                        if total_amount >= accrued_interest:
                            interest_portion = accrued_interest
                            principal_portion = total_amount - accrued_interest
                        else:
                            interest_portion = total_amount
                            principal_portion = Decimal('0.00')

                        # 3. Update loan balances
                        loan.paid_interest += interest_portion
                        loan.paid_principal += principal_portion
                        loan.paid_amount += total_amount
                        loan.last_interest_date = timezone.now()

                        if loan.paid_principal >= loan.principal_amount:
                            loan.status = 'COMPLETED'
                        loan.save()

                        # 4. Dynamically reduce accepted guarantors' liability
                        accepted_guarantors = loan.guarantors.filter(status='ACCEPTED')
                        if accepted_guarantors.exists():
                            rem_p = max(Decimal('0.00'), loan.principal_amount - loan.paid_principal)
                            new_reduced_share = round(rem_p / Decimal(accepted_guarantors.count()), 2)
                            accepted_guarantors.update(guaranteed_amount=new_reduced_share)

                # ==============================================================
                # B. REGULAR EDIR FEE ASSIGNMENT LOGIC
                # ==============================================================
                else:
                    for fee in fee_ids:
                        penalty_amount = Decimal(str(fee.get("penalty", "0")))
                        fee_assign = FeeAssignment.objects.filter(
                            id=fee.get("assignment_id"), user=change.user, transaction__isnull=True
                        ).first()

                        if fee_assign:
                            fee_assign.updated_date = timezone.now()
                            fee_assign.transaction = trx
                            fee_assign.save()

                            FeePenalty.objects.update_or_create(
                                fee_assignment=fee_assign,
                                defaults={
                                    "calculation_type": (
                                        edir.penalty_configuration.calculation_type
                                        if edir.penalty_configuration
                                        else ""
                                    ),
                                    "base_amount": Decimal(str(fee.get("amount", "0"))),
                                    "penalty_amount": penalty_amount,
                                    "days_late": fee.get("days_late", 0),
                                    "penalty_days": fee.get("penalty_days", 0),
                                    "increment_count": fee.get("increment_count", 0),
                                }
                            )

                # Update bank balance for CREATE action
                if bank_id:
                    Bank.objects.filter(id=bank_id).update(
                        amount=F("amount") + int(total_amount),
                        updated_date=timezone.now()
                    )

                change.trx = trx

        # Finalize change request
        change.status = "Approved"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()

        # Notifications
        payment_type_desc = "loan repayment" if is_loan_repayment else "payment"
        create_notification(
            user=change.maker,
            title=f"Your {payment_type_desc} {change.action} request Approved.".upper(),
            message=f"Dear {change.maker.full_name}, Your {payment_type_desc} of {total_amount:,.2f} ETB was approved by {checker.full_name}.",
            reference_id=change.id,
            notification_type="Payment",
        )
        if change.maker.id != change.user.id:
            create_notification(
                user=change.user,
                title=f"Your {payment_type_desc} {change.action} request Approved.".upper(),
                message=f"Dear {change.user.full_name}, Your {payment_type_desc} of {total_amount:,.2f} ETB was approved by {checker.full_name}.",
                reference_id=change.id,
                notification_type="Payment",
            )

        audit_log(
            action=f"APPROVE_{change.action}_PAYMENT",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id,
                "is_loan_repayment": is_loan_repayment
            }
        )
        return Response({"transaction_id": "payment approved successfully"}, status=201)

    except TransactionChangeRequest.DoesNotExist:
        return Response({'error': 'transaction request not found'}, status=status.HTTP_404_NOT_FOUND)
    except FeeAssignment.DoesNotExist:
        return Response({'error': 'fee assignment not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="APPROVE_PAYMENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "user_id": request.user.id,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
        )
        return Response(
            {"error": "Internal server error"},
            status=500,
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def reject_payment (request, id):
    try:
        change = TransactionChangeRequest.objects.get(id=id)
        reason = request.data.get('reason')
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Rejected"
        change.approved_at = timezone.now()
        change.checker = checker
        change.comment= reason
        change.save()
        create_notification(
            user=change.maker,
            title=f"Your payment {change.action} request rejected.".upper(),
            message=f"Dear {change.maker.full_name}, Your payment {change.action.lower()} request was rejected by {checker} with the reason: {reason}. ",
            reference_id = change.id,
            notification_type="Payment",
        )
        if change.maker.id != change.user.id:
            create_notification(
                user=change.user,
                title=f"Your payment {change.action} request rejected.".upper(),
                message=f"Dear {change.user.full_name}, Your payment {change.action.lower()} request was rejected by {checker} with the reason: {reason}. ",
                reference_id = change.id,
                notification_type="Payment",
            )
        audit_log(
            action="REJECT_PAYMENT",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "reason":reason,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Payment request rejected successfully"}, status=200)
    except TransactionChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Payment request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="REJECT_PAYMENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                        "request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def cancel_payment (request, id):
    try:
        change = TransactionChangeRequest.objects.get(id=id)
        checker = EdirUser.objects.filter(
            user=request.user,
            edir=change.edir,
            status="Active"
        ).only("id").first()
        if change.status != "PENDING":
            return Response(
                {"error": "Already processed"},
                status=status.HTTP_400_BAD_REQUEST
            )
        change.status = "Cancelled"
        change.approved_at = timezone.now()
        change.checker = checker
        change.save()
        create_notification(
            user=change.maker,
            title=f"Your payment {change.action} request cancelled.".upper(),
            message=f"Dear {change.maker.full_name}, Your payment {change.action.lower()} request was cancelled successfully. ",
            reference_id = change.id,
            notification_type="Payment",
        )
        audit_log(
            action="CANCEL_PAYMENT",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "request_id": id,
                "checker_user_id": checker.id
            }
        )
        return JsonResponse({"message": "Payment request cancelled successfully"}, status=200)
    except TransactionChangeRequest.DoesNotExist:
        return JsonResponse({"error": "Payment request is not found "}, status=404)
    except Exception as e:
        audit_log(
            action="CANCEL_PAYMENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                        "request_id": id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc(),}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

#change password
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def change_password(request):
    try:
        serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        audit_log(
            action="CHANGE_PASSWORD",
            request=request,
            status="SUCCESS",
            extra_data={
                "phone_number":user.phone_number,
                "user_id": user.id
            },
        )
        return Response({'detail': 'Password changed successfully'}, status=status.HTTP_200_OK)
    except Exception as e:
        audit_log(
            action="CHANGE_PASSWORD",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['POST'])
def add_event(request, edir_id):
    data = request.data  
    try:
        edir = Edir.objects.get(id=edir_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=edir,
            status="Active"
        ).only("id").first()

        title = data.get('title')
        description = data.get('description')
        caption = data.get('caption')
        date = data.get('date')
        location = data.get('location')
        image = request.FILES.get("image")

        event = Event.objects.create(
            edir = edir,
            title=title,
            description=description,
            caption=caption,
            date=date,
            location=location,
            image =image,
            made_by = maker,
        )
        event.save()
        audit_log(
            action="ADD_EVENT",
            request=request,
            status="SUCCESS",
            extra_data={
                "edir_id":edir_id,
                "user_id": maker.id
            },
        )
        return Response({'message': 'Event added by admin'}, status=status.HTTP_201_CREATED)

    except Edir.DoesNotExist:
        return Response({'error': 'edir not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="ADD_EVENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "edir_id":edir_id,
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def edir_event_list(request, edir_id):
    try:
        edir = Edir.objects.get(id=edir_id)
        event = Event.objects.filter(edir=edir, status="Active")
        limit = request.query_params.get("limit")
        if limit is not None:
            limit = int(limit)
            event = event[:limit]
        serializer = EventSerializer(event, many=True)
        return Response(serializer.data)
    except Edir.DoesNotExist:
        return Response({"detail": "Edir not added"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="FETCH_EVENT_LIST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "edir_id":edir_id,
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def popular_event_list(request):
    try:
        event = Event.objects.filter(edir__isnull=True, status="Active")
        serializer = EventSerializer(event, many=True)
        return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_POPULAR_EVENT_LIST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def event_detail(request, event_id):
    try:
        event = Event.objects.get(id=event_id)
        if request.method == 'GET':
            serializer = EventSerializer(event)
            return Response(serializer.data)
        elif request.method == "PUT":
            serializer = EventSerializer(event, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_200_OK)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    except Event.DoesNotExist:
        return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="EVENT_DETAIL",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "event_id": event_id,
                "user_id": request.user.id,
                "error": str(e),
                "traceback": traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
@csrf_exempt
@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def deactivate_event(request, event_id):
    try:
        event = Event.objects.get(id=event_id)
        maker = EdirUser.objects.filter(
            user=request.user,
            edir=event.edir,
            status="Active"
        ).only("id").first()
        event.status = "Not Active"
        event.updated_date = timezone.now()
        event.save()
        
        audit_log(
            action="DEACTIVATE_EVENT",
            request=request,
            status="SUCCESS",
            request_data=request.data,
            extra_data={
                "event_id":event_id,
                "user_id": maker.id
            },
        )
        return JsonResponse({"message": "Event deactivated successfully"}, status=200)
    except Event.DoesNotExist:
        return JsonResponse({"error": "Event not found"}, status=404)
    except Exception as e:
        audit_log(
            action="DEACTIVATE_EVENT",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "event_id": event_id,
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_helps(request):
    try:
        helps = Help.objects.all()
        serializer = HelpSerializer(helps, many=True)
        return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_HELP",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={
                "user_id": request.user.id,
                "error": str(e),
                "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# @api_view(["POST"])
# @permission_classes([IsAuthenticated])
# def save_device_token(request):
#     token = request.data.get("token")
#     if not token:
#         return Response({ "message": "Token is required."},status=400,)
#     DeviceToken.objects.update_or_create(
#         user=request.user,
#         defaults={"token": token}
#     )

#     return Response({"message": "Token saved"})

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_notifications(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        notifications = Notification.objects.filter(user=current_user, is_read = True ).order_by("-created_at")

        # serializer = NotificationSerializer(notifications, many=True)
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(notifications, request)
        serializer = NotificationSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
        # return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_NOTIFICATONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={ #"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch notifications"},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_unread_notifications(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        notifications = Notification.objects.filter(user=current_user, is_read = False ).order_by("-created_at")

        # serializer = NotificationSerializer(notifications, many=True)
        paginator = AmbaPagination()
        page = paginator.paginate_queryset(notifications, request)
        serializer = NotificationSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)
        # return Response(serializer.data)
    except Exception as e:
        audit_log(
            action="FETCH_UNREAD_NOTIFICATONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={ #"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to fetch unread notifications"},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unread_count(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        count = Notification.objects.filter(
            user=current_user,
            is_read=False,
        ).count()

        return Response( count)
    except Exception as e:
        audit_log(
            action="COUNT_UNREAD_NOTIFICATONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={#"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to count unread notifications"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def read_notification(request, id):
    try:
        notification = Notification.objects.get(id=id)
        if notification.is_read is not True :
            notification.is_read = True
            notification.save()

        serializer = NotificationSerializer(notification)

        return Response(serializer.data)
        # return Response(serializer.data)
        # return Response({"message": "Marked as read"})
    except Notification.DoesNotExist:
        return Response({"message": "Notification not found."}, status=404)
    except Exception as e:
        audit_log(
            action="READ_NOTIFICATONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={#"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to read notifications"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    
@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def mark_all_as_read(request, user_id):
    try:
        current_user = EdirUser.objects.get(id=user_id)
        Notification.objects.filter(
            user=current_user,
            is_read=False,
        ).update(is_read=True)
        return Response({"message": "All notifications marked as read."})
    except Exception as e:
        audit_log(
            action="MARK_ALL_AS_READ_NOTIFICATONS",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={#"edir_user_id": user_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback": traceback.format_exc()}
        )
        return Response(
            {"error": "Failed to mark all notifications as read"},
            status=status.HTTP_400_BAD_REQUEST,
        )

# def send_push_notification(user, title, body):
#     tokens = DeviceToken.objects.filter(user=user).values_list("token", flat=True)

#     for token in tokens:
#         message = messaging.Message(
#             notification=messaging.Notification(
#                 title=title,
#                 body=body,
#             ),
#             token=token,
#         )

#         messaging.send(message)

# def notify_user(user, title, message):
#     # Save to DB
#     Notification.objects.create(
#         user=user,
#         title=title,
#         message=message
#     )
#     # Send push
#     send_push_notification(user, title, message)


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def edir_penalty_configuration(request, edir_id):
    
    try:
        edir = get_object_or_404(Edir, id=edir_id)
        penalty, created = (PenaltyConfiguration.objects.get_or_create(edir=edir))

        # # GET
        if request.method == "GET":
            serializer = PenaltyConfigurationSerializer(penalty)
            return Response(serializer.data)

        # serializer = PenaltyConfigurationSerializer(
        #     configuration,
        #     data=request.data,
        #     partial=True
        # )
        # serializer.is_valid(raise_exception=True)
        # serializer.save()

        # return Response(serializer.data,status=status.HTTP_200_OK)
        # edir = Edir.objects.get(id=edir_id)
        penalty_request = PenaltyConfigurationChangeRequest.objects.filter(edir=edir, status="PENDING").first()
        if not penalty_request:
            maker = EdirUser.objects.filter(
                user=request.user,
                edir=edir,
                status="Active"
            ).only("id").first()
            PenaltyConfigurationChangeRequest.objects.create(
                edir=edir,
                penalty=penalty,
                action="UPDATE",
                old_value= model_to_json(penalty, exclude=["updated_date"]), 
                new_value=request.data,
                maker=maker,
                status="PENDING",
            )
            audit_log(
                action="UPDATE_PENALTY_REQUEST",
                request=request,
                status="SUCCESS",
                request_data=request.data,
                extra_data={
                    "edir_id":edir.id,
                    "maker_user_id": maker.id
                },
            )
            return Response("Message: Update request submitted successfully.", status=status.HTTP_200_OK)
        else:
            return Response({"error": "There is already a pending request for this Edir."}, status=status.HTTP_400_BAD_REQUEST)
    except Edir.DoesNotExist:
        return Response({"error": "Edir not found."},status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        audit_log(
            action="UPDATE_PENALTY_REQUEST",
            request=request,
            status="FAILED",
            request_data=request.data,
            extra_data={"edir_id": edir_id,
                        "user_id": request.user.id,
                        "error": str(e),
                        "traceback":traceback.format_exc()}
        )
        return Response(
            {'error': 'Internal server error'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
@api_view(["POST"])
def logout(request):
    try:
        refresh_token = request.data["refresh"]
        token = RefreshToken(refresh_token)
        token.blacklist()  # ✅ blacklist it
        return Response({"message": "Logged out"}, status=status.HTTP_205_RESET_CONTENT)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
from pathlib import Path

# from datetime import datetime, date
# from io import BytesIO

from django.http import HttpResponse
# from django.utils import timezone
from django.utils.dateparse import parse_date
# from django.db.models import Q

# from rest_framework.decorators import api_view, permission_classes
# from rest_framework.permissions import IsAuthenticated
# from rest_framework.response import Response
# from rest_framework import status

# from reportlab.lib import colors
# from reportlab.lib.enums import TA_CENTER, TA_LEFT
# from reportlab.lib.pagesizes import A3, landscape
# from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
# from reportlab.lib.units import mm
# from reportlab.platypus import (
#     SimpleDocTemplate,
#     Table,
#     TableStyle,
#     Paragraph,
#     Spacer,
#     KeepTogether,
# )

# from .models import EdirUser, Fee, FeeAssignment, Transaction


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def parse_report_dates(request):
    """Validate from_date/to_date and enforce a maximum range of one year."""
    from_date_raw = request.query_params.get("from_date")
    to_date_raw = request.query_params.get("to_date")

    if not from_date_raw or not to_date_raw:
        return None, None, Response(
            {
                "error": "Both from_date and to_date are required.",
                "expected_format": "YYYY-MM-DD",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    from_date = parse_date(from_date_raw)
    to_date = parse_date(to_date_raw)

    if not from_date or not to_date:
        return None, None, Response(
            {
                "error": "Invalid date format.",
                "expected_format": "YYYY-MM-DD",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if from_date > to_date:
        return None, None, Response(
            {"error": "from_date cannot be later than to_date."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Exactly one calendar year is permitted.
    try:
        max_date = from_date.replace(year=from_date.year + 1)
    except ValueError:
        # Handles Feb 29 when the following year is not a leap year.
        max_date = from_date.replace(year=from_date.year + 1, day=28)

    if to_date > max_date:
        return None, None, Response(
            {"error": "The report date range cannot exceed one year."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return from_date, to_date, None


def get_active_committee_member(request, edir_id):
    """Return the user's active committee membership for this edir, if any."""
    return EdirUser.objects.filter(
        user=request.user,
        edir_id=edir_id,
        status="Active",
        is_committee=True,
        edir__isnull=False,
    ).select_related("edir", "user").first()


def date_to_datetime_start(value):
    return timezone.make_aware(
        datetime.combine(value, datetime.min.time()),
        timezone.get_current_timezone(),
    )


def date_to_datetime_end(value):
    return timezone.make_aware(
        datetime.combine(value, datetime.max.time()),
        timezone.get_current_timezone(),
    )


def fee_column_name(fee):
    """
    Build the dynamic column label for a fee.
    Monthly fee names should be stored in Fee.name (e.g. 'Sep 2026').
    """
    category = (fee.category or "Fee").strip()
    name = (fee.name or "").strip()

    if category == "Monthly Fee":
        return name or fee.payment_date.strftime("%b %Y") if fee.payment_date else (name or "Monthly Fee")

    if category == "Funeral Contribution":
        supported_member_name = (
            fee.supported_member.full_name
            if fee.supported_member_id and fee.supported_member
            else ""
        )
        if supported_member_name:
            return f"Funeral Contribution for {supported_member_name}"
        return name or category
    if category == "Sickness Support":
            supported_member_name = (
                fee.supported_member.full_name
                if fee.supported_member_id and fee.supported_member
                else ""
            )
            if supported_member_name:
                return f"Sickness Support for {supported_member_name}"
            return name or category
    if name:
        return name

    return category


def transaction_is_paid(transaction):
    return bool(
        transaction
        and transaction.transaction_type == "PAYMENT"
        and transaction.payment_status.upper() == "PAID"
    )


def payment_method_display(transaction):
    if not transaction:
        return "—"

    # Prefer the transaction's payment method, fall back to its deposit.
    method = transaction.payment_method
    if not method and transaction.deposit_id and transaction.deposit:
        method = transaction.deposit.payment_method

    if not method:
        return "—"

    return "Cash" if method.upper() == "CASH" else (
        "Transfer" if method.upper() == "TRANSFER" else method
    )


def bank_name_display(transaction):
    if not transaction or not transaction.deposit_id or not transaction.deposit:
        return "—"

    bank = transaction.deposit.bank
    return bank.bank_name if bank else "—"


def payment_date_display(transaction):
    if not transaction:
        return "—"
    return timezone.localtime(transaction.created_at).strftime("%d/%m/%Y")


def money_display(amount):
    try:
        return f"{amount:,.2f} ETB" if float(amount) % 1 else f"{float(amount):,.0f} ETB"
    except (TypeError, ValueError):
        return "—"


def pdf_response(buffer, filename):
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


def make_pdf_table(data, col_widths=None, font_size=7, repeat_rows=1):
    table = Table(
        data,
        colWidths=col_widths,
        repeatRows=repeat_rows,
        hAlign="LEFT",
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2B3945")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), font_size),
                ("LEADING", (0, 0), (-1, -1), font_size + 2),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#B8C1C8")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                    colors.white,
                    colors.HexColor("#F3F6F8"),
                ]),
            ]
        )
    )
    return table


def get_report_fees(edir_id, from_date, to_date):
    """
    Select fee records created within the requested period.
    Fee.created_date is a DateTimeField.
    """
    start_dt = date_to_datetime_start(from_date)
    end_dt = date_to_datetime_end(to_date)

    return list(
        Fee.objects.filter(
            edir_id=edir_id,
            fee_type="Fee",
            created_date__gte=start_dt,
            created_date__lte=end_dt,
        )
        .select_related("supported_member")
        .order_by("created_date", "id")
    )


def get_report_members(edir_id):
    return list(
        EdirUser.objects.filter(
            edir_id=edir_id,
            status="Active",
        )
        .select_related("user", "edir")
        .order_by("full_name", "id")
    )


def get_assignment_map(fees, members):
    """Map (member_id, fee_id) to its active assignment."""
    if not fees or not members:
        return {}

    assignments = (
        FeeAssignment.objects.filter(
            fee_id__in=[fee.id for fee in fees],
            user_id__in=[member.id for member in members],
            status="Active",
        )
        .select_related(
            "fee",
            "user",
            "transaction",
            "transaction__deposit",
            "transaction__deposit__bank",
        )
        .order_by("id")
    )

    result = {}
    for assignment in assignments:
        key = (assignment.user_id, assignment.fee_id)
        # If legacy data contains duplicates, prefer an assignment with a paid transaction.
        existing = result.get(key)
        current_paid = transaction_is_paid(assignment.transaction)
        existing_paid = transaction_is_paid(existing.transaction) if existing else False
        if existing is None or (current_paid and not existing_paid):
            result[key] = assignment

    return result


# ---------------------------------------------------------------------------
# Report 1: Member x Fee Status Matrix
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def member_fee_status_report(request, edir_id):
    from_date, to_date, date_error = parse_report_dates(request)
    if date_error:
        return date_error

    committee_member = get_active_committee_member(request, edir_id)
    if not committee_member:
        return Response(
            {"error": "Only an active committee member of this edir can generate reports."},
            status=status.HTTP_403_FORBIDDEN,
        )

    try:
        fees = get_report_fees(edir_id, from_date, to_date)
        members = get_report_members(edir_id)
        assignment_map = get_assignment_map(fees, members)

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=10 * mm,
            leftMargin=10 * mm,
            topMargin=10 * mm,
            bottomMargin=10 * mm,
            title="Member Fee Status Report",
            author="Edir Amba",
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#2B3945"),
            spaceAfter=6,
        )
        subtitle_style = ParagraphStyle(
            "ReportSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=12,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
        cell_style = ParagraphStyle(
            "Cell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=6.5,
            leading=8,
            alignment=TA_LEFT,
            wordWrap="CJK",
        )
        header_style = ParagraphStyle(
            "Header",
            parent=cell_style,
            fontName="Helvetica-Bold",
            textColor=colors.white,
            alignment=TA_CENTER,
        )

        story = [
            Paragraph("Member Fee Status Report", title_style),
            Paragraph(
                f"Edir: {committee_member.edir.name} &nbsp;&nbsp;|&nbsp;&nbsp; "
                f"Period: {from_date:%d/%m/%Y} - {to_date:%d/%m/%Y} "
                f"&nbsp;&nbsp;|&nbsp;&nbsp; Generated: {timezone.localtime():%d/%m/%Y %H:%M}",
                subtitle_style,
            ),
        ]

        # A4 portrait fits at most six fee columns per page. The member identity
        # columns are repeated on every fee-group page so each page is readable.
        if not fees:
            story.append(
                Paragraph(
                    "No fee records were created within the selected date range.",
                    styles["Normal"],
                )
            )
        elif not members:
            story.append(
                Paragraph("No active members were found for this edir.", styles["Normal"])
            )
        else:
            page_width = A4[0] - 20 * mm
            fixed_widths = [9 * mm, 38 * mm, 27 * mm]
            fee_width = (page_width - sum(fixed_widths)) / 6
            fee_groups = [fees[i:i + 6] for i in range(0, len(fees), 6)]

            for group_index, fee_group in enumerate(fee_groups):
                if group_index > 0:
                    story.append(PageBreak())
                    # Repeat the report heading and period on each fee-group page.
                    story.append(Paragraph("Member Fee Status Report", title_style))
                    story.append(
                        Paragraph(
                            f"Edir: {committee_member.edir.name} &nbsp;&nbsp;|&nbsp;&nbsp; "
                            f"Period: {from_date:%d/%m/%Y} - {to_date:%d/%m/%Y} "
                            f"&nbsp;&nbsp;|&nbsp;&nbsp; Generated: {timezone.localtime():%d/%m/%Y %H:%M}",
                            subtitle_style,
                        )
                    )

                group_start = group_index * 6 + 1
                group_end = group_start + len(fee_group) - 1
                story.append(
                    Paragraph(
                        f"Fees {group_start}–{group_end} of {len(fees)}",
                        ParagraphStyle(
                            f"FeeGroupLabel{group_index}",
                            parent=styles["Normal"],
                            fontName="Helvetica-Bold",
                            fontSize=8,
                            leading=10,
                            alignment=TA_CENTER,
                            spaceAfter=5,
                        ),
                    )
                )

                header = [
                    Paragraph("No.", header_style),
                    Paragraph("Member Name", header_style),
                    Paragraph("Phone Number", header_style),
                ]
                header.extend(
                    Paragraph(str(fee_column_name(fee)).replace("&", "&amp;"), header_style)
                    for fee in fee_group
                )

                rows = [header]
                for index, member in enumerate(members, start=1):
                    row = [
                        str(index),
                        Paragraph((member.full_name or "Unnamed member").replace("&", "&amp;"), cell_style),
                        Paragraph((member.phone_number or "—").replace("&", "&amp;"), cell_style),
                    ]
                    
                    for fee in fee_group:
                        assignment = assignment_map.get((member.id, fee.id))
                        if assignment is None:
                            row.append("Not assigned")
                            continue

                        transaction = assignment.transaction
                        if not transaction_is_paid(transaction):
                            row.append("Not paid")
                            continue

                        method = payment_method_display(transaction)
                        bank = bank_name_display(transaction)
                        amount = money_display(fee.amount)
                        paid_date = payment_date_display(transaction)

                        cell_parts = [amount, paid_date, method]
                        if bank != "—":
                            cell_parts.append(bank)

                        cell_text = "<br/>".join(cell_parts)
                        row.append(Paragraph(cell_text, cell_style))

                    rows.append(row)

                col_widths = fixed_widths + [fee_width] * len(fee_group)
                story.append(make_pdf_table(rows, col_widths, font_size=6))
                story.append(Spacer(1, 3 * mm))
                story.append(
                    Paragraph(
                        "A dash (—) means no paid transaction is recorded for that member and fee. "
                        "Amounts shown are configured fee amounts; the current data model does "
                        "not store a separate paid amount on each fee assignment.",
                        styles["Italic"],
                    )
                )

        doc.build(story)
        filename = f"member_fee_status_edir_{edir_id}_{from_date}_{to_date}.pdf"
        return pdf_response(buffer, filename)

    except Exception:
        # Full exception details should be logged server-side, not exposed to clients.
        import logging
        logging.getLogger(__name__).exception(
            "Failed to generate member fee status report for edir_id=%s", edir_id
        )
        return Response(
            {"error": "Failed to generate member fee status report."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


# ---------------------------------------------------------------------------
# Report 2: Payment Details (one row per paid fee assignment)
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def payment_details_report(request, edir_id):
    from_date, to_date, date_error = parse_report_dates(request)
    if date_error:
        return date_error

    committee_member = get_active_committee_member(request, edir_id)
    if not committee_member:
        return Response(
            {"error": "Only an active committee member of this edir can generate reports."},
            status=status.HTTP_403_FORBIDDEN,
        )

    try:
        start_dt = date_to_datetime_start(from_date)
        end_dt = date_to_datetime_end(to_date)

        assignments = (
            FeeAssignment.objects.filter(
                fee__edir_id=edir_id,
                fee__fee_type="Fee",
                transaction__transaction_type="PAYMENT",
                transaction__payment_status__in=["Paid", "PAID"],
                transaction__created_at__gte=start_dt,
                transaction__created_at__lte=end_dt,
            )
            .select_related(
                "fee",
                "fee__supported_member",
                "user",
                "transaction",
                "transaction__deposit",
                "transaction__deposit__bank",
            )
            .order_by("transaction__created_at", "user__full_name", "fee__id")
        )

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=10 * mm,
            leftMargin=10 * mm,
            topMargin=10 * mm,
            bottomMargin=10 * mm,
            title="Payment Details Report",
            author="Edir Amba",
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "PaymentTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#2B3945"),
            spaceAfter=6,
        )
        subtitle_style = ParagraphStyle(
            "PaymentSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=12,
            alignment=TA_CENTER,
            spaceAfter=12,
        )

        story = [
            Paragraph("Payment Details Report", title_style),
            Paragraph(
                f"Edir: {committee_member.edir.name} &nbsp;&nbsp;|&nbsp;&nbsp; "
                f"Period: {from_date:%d/%m/%Y} - {to_date:%d/%m/%Y} "
                f"&nbsp;&nbsp;|&nbsp;&nbsp; Generated: {timezone.localtime():%d/%m/%Y %H:%M}",
                subtitle_style,
            ),
        ]

        data = [[
            "No.",
            "Date",
            "Member",
            "Phone Number",
            "Fee",
            "Amount",
            "Payment Method",
            "Bank",
        ]]

        total_fee_amount = 0
        count = 0

        for assignment in assignments:
            # Ignore disabled assignments even if old transaction data remains attached.
            if assignment.status != "Active" or not assignment.user:
                continue

            transaction = assignment.transaction
            member = assignment.user
            fee = assignment.fee

            count += 1
            amount = fee.amount or 0
            total_fee_amount += amount

            data.append([
                str(count),
                payment_date_display(transaction),
                member.full_name or "Unnamed member",
                member.phone_number or "—",
                fee_column_name(fee),
                money_display(amount),
                payment_method_display(transaction),
                bank_name_display(transaction)
                # if payment_method_display(transaction) == "Transfer"
                # else "—",
            ])

        if count == 0:
            story.append(
                Paragraph(
                    "No paid fee assignments were found within the selected payment date range.",
                    styles["Normal"],
                )
            )
        else:
            # Total width = 190 mm, matching A4 portrait width minus margins.
            widths = [
                8 * mm, 18 * mm, 32 * mm, 22 * mm,
                40 * mm, 20 * mm, 22 * mm, 28 * mm,
            ]
            story.append(make_pdf_table(data, widths, font_size=6.5))
            story.append(Spacer(1, 4 * mm))
            story.append(
                Paragraph(
                    f"Fee amount total (based on Fee.amount): {money_display(total_fee_amount)}",
                    styles["Normal"],
                )
            )
            story.append(Spacer(1, 2 * mm))
            story.append(
                Paragraph(
                    "This total sums the configured fee amount for each paid fee assignment. "
                    "If one transaction pays multiple fees, the actual amount allocated to each "
                    "fee cannot be verified from the current schema because FeeAssignment has "
                    "no individual paid-amount field.",
                    styles["Italic"],
                )
            )

        doc.build(story)
        filename = f"payment_details_edir_{edir_id}_{from_date}_{to_date}.pdf"
        return pdf_response(buffer, filename)

    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Failed to generate payment details report for edir_id=%s", edir_id
        )
        return Response(
            {"error": "Failed to generate payment details report."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


# ---------------------------------------------------------------------------
# Report 3: Financial Summary Report
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def financial_summary_report(request, edir_id):
    # from decimal import Decimal
    # from .models import FeePenalty

    from_date, to_date, date_error = parse_report_dates(request)
    if date_error:
        return date_error

    committee_member = get_active_committee_member(request, edir_id)
    if not committee_member:
        return Response(
            {"error": ( "Only an active committee member of this edir can generate reports.")},
            status=status.HTTP_403_FORBIDDEN,
        )

    try:
        start_dt = date_to_datetime_start(from_date)
        end_dt = date_to_datetime_end(to_date)

        # ---------------------------------------------------------------
        # 1. Expected fee amount
        # Fee amount multiplied by the number of active assignments.
        # ---------------------------------------------------------------
        fees_created_in_period = Fee.objects.filter(
            edir_id=edir_id,
            fee_type="Fee",
            created_date__gte=start_dt,
            created_date__lte=end_dt,
        ).order_by("created_date", "id")

        expected_fee_amount = Decimal("0.00")

        for fee in fees_created_in_period:
            assigned_members = FeeAssignment.objects.filter(
                fee=fee,
                status="Active",
                user__isnull=False,
            ).count()

            expected_fee_amount += (
                Decimal(str(fee.amount or 0)) * assigned_members
            )

        # ---------------------------------------------------------------
        # 2 & 3. Fee collections during the payment date range.
        # Split fees by when the fee record was created.
        # Use unique transaction IDs so a transaction is not counted twice.
        # ---------------------------------------------------------------
        paid_fee_assignments = (
            FeeAssignment.objects.filter(
                fee__edir_id=edir_id,
                fee__fee_type="Fee",
                status="Active",
                transaction__transaction_type="PAYMENT",
                transaction__payment_status__in=["Paid", "PAID"],
                transaction__created_at__gte=start_dt,
                transaction__created_at__lte=end_dt,
            )
            .select_related("fee", "transaction")
            .order_by("transaction__created_at", "id")
        )

        current_period_transactions = {}
        previous_period_transactions = {}

        for assignment in paid_fee_assignments:
            trx = assignment.transaction

            if not trx:
                continue

            # Deduplicate within each category by transaction ID.
            if start_dt <= assignment.fee.created_date <= end_dt:
                current_period_transactions[trx.id] = trx.amount or 0
            elif assignment.fee.created_date < start_dt:
                previous_period_transactions[trx.id] = trx.amount or 0

        current_period_fee_collections = sum(
            Decimal(str(amount))
            for amount in current_period_transactions.values()
        )

        previous_period_fee_collections = sum(
            Decimal(str(amount))
            for amount in previous_period_transactions.values()
        )

        # ---------------------------------------------------------------
        # 4. Penalties.
        # Per your current design, calculate this from FeePenalty records
        # using calculated_at and penalty_amount.
        # ---------------------------------------------------------------
        penalty_collected = (
            FeePenalty.objects.filter(
                fee_assignment__fee__edir_id=edir_id,
                fee_assignment__fee__fee_type="Fee",
                calculated_at__gte=start_dt,
                calculated_at__lte=end_dt,
            ).aggregate(
                total=Sum("penalty_amount")
            )["total"]
            or Decimal("0.00")
        )

        # ---------------------------------------------------------------
        # 5. Other income collected during the selected period.
        # Income records are Fee records with fee_type="Income".
        # Their linked paid transactions determine the collection date.
        # ---------------------------------------------------------------
        income_assignments = (
            FeeAssignment.objects.filter(
                fee__edir_id=edir_id,
                fee__fee_type="Income",
                transaction__transaction_type="PAYMENT",
                transaction__payment_status__in=["Paid", "PAID"],
                transaction__created_at__gte=start_dt,
                transaction__created_at__lte=end_dt,
            )
            .select_related("transaction")
            .order_by("transaction__created_at", "id")
        )

        income_transactions = {}
        for assignment in income_assignments:
            trx = assignment.transaction
            if trx:
                income_transactions[trx.id] = trx.amount or 0

        other_income_collected = sum(
            Decimal(str(amount))
            for amount in income_transactions.values()
        )

        # ---------------------------------------------------------------
        # 6. Total income
        # ---------------------------------------------------------------
        total_income = (
            current_period_fee_collections
            + previous_period_fee_collections
            + penalty_collected
            + other_income_collected
        )

        # ---------------------------------------------------------------
        # 7. Expenses.
        # Expense records are stored in Fee with fee_type="Expense".
        # payment_date is used as the expense date.
        # ---------------------------------------------------------------
        expense_records = Fee.objects.filter(
            edir_id=edir_id,
            fee_type="Expense",
            payment_date__gte=from_date,
            payment_date__lte=to_date,
            status="Active",
        )

        total_expenses = sum(
            (
                Decimal(str(expense.amount or 0))
                for expense in expense_records
            ),
            Decimal("0.00"),
        )

        # ---------------------------------------------------------------
        # 8. Remaining balance
        # ---------------------------------------------------------------
        remaining_balance = total_income - total_expenses

        # ---------------------------------------------------------------
        # Build PDF
        # ---------------------------------------------------------------
        buffer = BytesIO()

        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=18 * mm,
            leftMargin=18 * mm,
            topMargin=15 * mm,
            bottomMargin=15 * mm,
            title="Financial Summary Report",
            author="Edir Amba",
        )

        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "FinancialSummaryTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=17,
            leading=21,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#2B3945"),
            spaceAfter=8,
        )

        subtitle_style = ParagraphStyle(
            "FinancialSummarySubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
            alignment=TA_CENTER,
            spaceAfter=18,
        )

        section_style = ParagraphStyle(
            "FinancialSummarySection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=colors.HexColor("#2B3945"),
            spaceBefore=10,
            spaceAfter=6,
        )

        story = [
            Paragraph("Financial Summary Report", title_style),
            Paragraph(
                f"Edir: {committee_member.edir.name}<br/>"
                f"Period: {from_date:%d/%m/%Y} - {to_date:%d/%m/%Y}<br/>"
                f"Generated: {timezone.localtime():%d/%m/%Y %H:%M}",
                subtitle_style,
            ),
            Paragraph("Financial Overview", section_style),
        ]

        summary_rows = [
            ["No.", "Description", "Amount (ETB)"],
            [
                "1",
                "Expected fee amount",
                money_display(expected_fee_amount),
            ],
            [
                "2",
                "Collected from fees created during this period",
                money_display(current_period_fee_collections),
            ],
            [
                "3",
                "Collected from fees created before this period",
                money_display(previous_period_fee_collections),
            ],
            [
                "4",
                "Penalty amount recorded during this period",
                money_display(penalty_collected),
            ],
            [
                "5",
                "Other income collected during this period",
                money_display(other_income_collected),
            ],
            [
                "6",
                "TOTAL INCOME",
                money_display(total_income),
            ],
            [
                "7",
                "Total expenses",
                money_display(total_expenses),
            ],
            [
                "8",
                "REMAINING BALANCE",
                money_display(remaining_balance),
            ],
        ]

        summary_table = make_pdf_table(
            summary_rows,
            col_widths=[15 * mm, 105 * mm, 45 * mm],
            font_size=8,
        )

        # Highlight the total income and remaining balance rows.
        summary_table.setStyle(
            TableStyle(
                [
                    (
                        "BACKGROUND",
                        (0, 6),
                        (-1, 6),
                        colors.HexColor("#E5EDF2"),
                    ),
                    (
                        "FONTNAME",
                        (0, 6),
                        (-1, 6),
                        "Helvetica-Bold",
                    ),
                    (
                        "BACKGROUND",
                        (0, 8),
                        (-1, 8),
                        colors.HexColor("#E5EDF2"),
                    ),
                    (
                        "FONTNAME",
                        (0, 8),
                        (-1, 8),
                        "Helvetica-Bold",
                    ),
                    ("ALIGN", (0, 1), (0, -1), "CENTER"),
                    ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
                ]
            )
        )

        story.append(summary_table)
        story.append(Spacer(1, 8 * mm))

        story.append(
            Paragraph("Calculation Notes", section_style)
        )

        notes = [
            "Expected fees are calculated from fees created within the selected period, multiplied by their active assigned-member counts.",
            "Fee collections are grouped by the fee record's creation date and the linked transaction's payment date.",
            "Penalty amounts are summed separately from FeePenalty.penalty_amount using calculated_at.",
            "Other income is based on paid PAYMENT transactions linked to Income fee records.",
            "Expenses are summed from Expense fee records whose payment_date falls within the selected period.",
            "Remaining balance equals total income minus total expenses.",
        ]

        for note in notes:
            story.append(
                Paragraph(
                    f"&bull; {note}",
                    styles["Normal"],
                )
            )
            story.append(Spacer(1, 2 * mm))

        doc.build(story)

        filename = (
            f"financial_summary_edir_{edir_id}_"
            f"{from_date}_{to_date}.pdf"
        )

        return pdf_response(buffer, filename)

    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Failed to generate financial summary report for edir_id=%s",
            edir_id,
        )

        return Response(
            {"error": "Failed to generate financial summary report."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_pin(request):
    pin = request.data.get("password")

    if not pin:
        return Response(
            {"detail": "PIN is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not request.user.check_password(pin):
        return Response(
            {"detail": "Incorrect PIN."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {
            "success": True,
            "message": "PIN verified successfully.",
        },
        status=status.HTTP_200_OK,
    )