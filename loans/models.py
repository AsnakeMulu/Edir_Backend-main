from decimal import Decimal
from django.db import models
from api.models import Edir, EdirUser, Fee

from django.utils import timezone

class LoanConfig(models.Model):
    INTEREST_TYPE_CHOICES = [
        ('FLAT', 'Flat Fee'),
        ('PERCENTAGE', 'Percentage'),
    ]

    edir = models.OneToOneField(Edir, on_delete=models.CASCADE, related_name='loan_config')
    enabled = models.BooleanField(default=True)
    interest_type = models.CharField(max_length=15, choices=INTEREST_TYPE_CHOICES, default='FLAT')
    interest_value = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    min_amount = models.DecimalField(max_digits=10, decimal_places=2, default=1000.00)
    max_amount = models.DecimalField(max_digits=10, decimal_places=2, default=50000.00)
    min_guarantors = models.PositiveIntegerField(default=2)

    # 1. Borrower Count Limit (Max ongoing loans: Pending + Active)
    max_loans_per_borrower = models.PositiveIntegerField(default=1)

    # 2. NEW: Borrower Debt Amount Ceiling (Max total unpaid amount: Pending + Active)
    max_ongoing_loan_amount_per_borrower = models.DecimalField(
        max_digits=12, decimal_places=2, default=50000.00
    )

    # 3. Guarantor Count Limit (Pending Accepted + Active)
    max_active_guarantees_per_member = models.PositiveIntegerField(default=3)

    # 4. Guarantor Liability Ceiling (Pending Accepted + Active after payment reductions)
    max_guarantee_liability_per_member = models.DecimalField(
        max_digits=12, decimal_places=2, default=20000.00
    )

    max_duration_months = models.PositiveIntegerField(default=6)
    requires_all_committee_approval = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"LoanConfig for Edir {self.edir_id}"

from django.db import models
from django.conf import settings
from django.utils import timezone


class LoanConfigChangeRequest(models.Model):
    ACTION_CHOICES = (
            ("CREATE", "Create"),
            ("UPDATE", "Update"),
            ("DISABLE", "Disable"),
        )
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ("CANCELLED", "Cancelled"),
    ]

    edir = models.ForeignKey(
        Edir,
        on_delete=models.CASCADE,
        related_name='loan_config_change_requests'
    )
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    maker = models.ForeignKey(
        EdirUser,
        on_delete=models.PROTECT,
        related_name='loan_config_requests_made'
    )

    checker = models.ForeignKey(
        EdirUser,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='loan_config_requests_checked'
    )

    # Store the complete proposed configuration
    new_value = models.JSONField()
    old_value = models.JSONField(null=True, blank=True)
    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    remarks = models.TextField(null=True, blank=True )

    created_at = models.DateTimeField(auto_now_add=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Loan Config Request - {self.edir_id} - {self.status}"

class Loan(models.Model):
    STATUS_CHOICES = [
        ('PENDING_GUARANTORS', 'Pending Guarantors'),
        ('GUARANTOR_REJECTED', 'Guarantor Rejected'),
        ('PENDING_COMMITTEE', 'Pending Committee Consensus'),
        ('PENDING_DISBURSEMENT', 'Pending Disbursement'), 
        ('APPROVED', 'Approved'),
        ('ACTIVE', 'Active'),
        ('COMPLETED', 'Completed'),
        ('REJECTED', 'Rejected'),
        ('CANCELLED', 'Cancelled by Requester'),
    ]

    edir = models.ForeignKey(Edir, on_delete=models.CASCADE, related_name='loans')
    borrower = models.ForeignKey(EdirUser, on_delete=models.CASCADE, related_name='borrowed_loans')
    principal_amount = models.DecimalField(max_digits=10, decimal_places=2)
    interest_amount = models.DecimalField(max_digits=10, decimal_places=2)
    total_payable = models.DecimalField(max_digits=10, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    duration_months = models.PositiveIntegerField(default=6)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PENDING_GUARANTORS')
    fee = models.ForeignKey(Fee, on_delete=models.SET_NULL, null=True, blank=True, related_name='loan_disbursements')
    
    # Repayment & Accrual Tracking
    paid_principal = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    paid_interest = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    
    # Process Completion / Disbursement date
    disbursed_at = models.DateTimeField(null=True, blank=True)
    # Tracks the date of the last interest settlement
    last_interest_date = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
    def get_live_financials(self, as_of=None):
        if as_of is None:
            as_of = timezone.now()

        rem_principal = max(Decimal('0.00'), self.principal_amount - self.paid_principal)

        # Interest only accrues AFTER actual disbursement
        if not self.disbursed_at or self.status in [
            'PENDING_GUARANTORS', 'GUARANTOR_REJECTED', 'PENDING_COMMITTEE', 
            'PENDING_DISBURSEMENT', 'CANCELLED', 'REJECTED'
        ]:
            return {
                'initial_principal': self.principal_amount,
                'remaining_principal': rem_principal,
                'days_elapsed': 0,
                'accrued_interest_to_date': Decimal('0.00'),
                'total_due_today': rem_principal,
                'total_repaid': Decimal('0.00'),
                'total_principal_paid': Decimal('0.00'),
                'total_interest_paid': Decimal('0.00'),
                'annual_rate': Decimal('0.00'),
            }

        start_date = self.last_interest_date or self.disbursed_at
        days_elapsed = max(0, (as_of.date() - start_date.date()).days)

        config = getattr(self.edir, 'loan_config', None)
        annual_rate = config.interest_value if config else Decimal('24.00')

        if rem_principal == 0 and self.status == 'COMPLETED':
            accrued_interest = Decimal('0.00')
        else:
            accrued_interest = round(
                rem_principal * (annual_rate / Decimal('100.0')) * (Decimal(days_elapsed) / Decimal('365.0')), 
                2
            )

        return {
            'initial_principal': self.principal_amount,
            'remaining_principal': rem_principal,
            'days_elapsed': days_elapsed,
            'accrued_interest_to_date': accrued_interest,
            'total_due_today': rem_principal + accrued_interest,
            'total_repaid': self.paid_principal + self.paid_interest,
            'total_principal_paid': self.paid_principal,
            'total_interest_paid': self.paid_interest,
            'annual_rate': annual_rate,
        }
    
    @property
    def remaining_balance(self):
        return max(Decimal('0.00'), self.total_payable - self.paid_amount)

    @property
    def remaining_principal(self):
        if self.total_payable <= 0:
            return Decimal('0.00')
        principal_ratio = self.principal_amount / self.total_payable
        return round(self.remaining_balance * principal_ratio, 2)

    @property
    def remaining_fee(self):
        return max(Decimal('0.00'), self.remaining_balance - self.remaining_principal)

    @property
    def monthly_installment(self):
        if self.duration_months > 0:
            installment = round(self.total_payable / Decimal(self.duration_months), 2)
            return min(installment, self.remaining_balance)
        return self.remaining_balance

    def __str__(self):
        return f"Loan #{self.id} - {self.borrower.full_name} ({self.status})"

class LoanGuarantor(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('ACCEPTED', 'Accepted'),
        ('DECLINED', 'Declined'),
        ('REPLACEMENT_REQUESTED', 'Replacement Requested'),
    ]

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name='guarantors')
    guarantor = models.ForeignKey(EdirUser, on_delete=models.CASCADE, related_name='loan_guarantees')
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='PENDING')
    guaranteed_amount = models.DecimalField(max_digits=10, decimal_places=2)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('loan', 'guarantor')

    def __str__(self):
        return f"{self.guarantor.full_name} -> Loan #{self.loan_id} ({self.status})"


class LoanCommitteeApproval(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name='committee_approvals')
    committee_member = models.ForeignKey(EdirUser, on_delete=models.CASCADE, related_name='loan_approvals')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    comment = models.CharField(max_length=255, blank=True, null=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('loan', 'committee_member')