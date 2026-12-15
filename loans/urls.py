from django.urls import path
from . import views

urlpatterns = [
    # Edir-scoped Loan Management
    path('edir/<int:edir_id>/config/', views.loan_config_detail, name='loan-config'),
    path('edir/<int:edir_id>/request/', views.request_loan, name='loan-request'),
    path('edir/<int:edir_id>/my-requests/', views.my_loan_requests, name='my-loan-requests'),
    path('edir/<int:edir_id>/guarantee-requests/', views.my_guarantee_requests, name='guarantee-requests'),
    path('edir/<int:edir_id>/eligible-guarantors/', views.get_eligible_guarantors, name='eligible-guarantors'),
    path('edir/<int:edir_id>/banks/', views.get_edir_banks, name='edir-banks'),

    # Individual Loan Actions
    path('<int:loan_id>/details/', views.loan_details, name='loan-details'),
    path('<int:loan_id>/respond-guarantor/', views.respond_guarantor, name='respond-guarantor'),
    path('<int:loan_id>/request-replacement/', views.request_guarantor_replacement, name='request-replacement'),
    path('<int:loan_id>/replace-guarantor/', views.replace_guarantor, name='replace-guarantor'),
    path('<int:loan_id>/add-guarantor/', views.add_guarantor, name='add-guarantor'),
    path('<int:loan_id>/remove-guarantor/<int:guarantor_id>/', views.remove_pending_guarantor, name='remove-pending-guarantor'),
    path('<int:loan_id>/cancel/', views.cancel_loan, name='cancel-loan'),
    path('<int:loan_id>/pay/', views.submit_loan_payment, name='submit-loan-payment'),
    path('<int:loan_id>/disburse/', views.disburse_loan, name='disburse-loan'),
    path('<int:loan_id>/committee-decision/', views.committee_decision, name='committee-decision'),
    path('payment-request/<int:request_id>/approve/', views.approve_loan_payment, name='approve-loan-payment'),
    path('payment-request/<int:request_id>/reject/', views.reject_loan_payment, name='reject-loan-payment'),

     path(
        'edir/<int:edir_id>/config/',
        views.loan_config_detail,
        name='loan-config-detail'
    ),

    path(
        'edir/<int:edir_id>/config/request/',
        views.create_loan_config_request,
        name='create-loan-config-request'
    ),

    path(
        'config/request/<int:request_id>/review/',
        views.review_loan_config_request,
        name='review-loan-config-request'
    ),
    path('<int:loan_id>/request-disbursement/', views.submit_disbursement_request, name='submit-disbursement-request'),
path('disbursement-request/<int:request_id>/approve/', views.approve_disbursement, name='approve-disbursement'),
path('disbursement-request/<int:request_id>/reject/', views.reject_disbursement, name='reject-disbursement'),
# In loan/urls.py:
path('edir/<int:edir_id>/pending-badge-count/', views.get_pending_loan_badge_count, name='pending-loan-badge-count'),
]