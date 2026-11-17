from decimal import Decimal
from django.db import models
from api.models import Edir, EdirUser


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
    
    # Dynamic Limits
    max_active_guarantees_per_member = models.PositiveIntegerField(default=3)  # Max 3 persons
    max_guarantee_liability_per_member = models.DecimalField(                  # Max 20,000 ETB
        max_digits=12, decimal_places=2, default=20000.00
    )
    
    max_duration_months = models.PositiveIntegerField(default=6)
    requires_all_committee_approval = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"LoanConfig for Edir {self.edir_id}"

class Loan(models.Model):
    STATUS_CHOICES = [
        ('PENDING_GUARANTORS', 'Pending Guarantors'),
        ('GUARANTOR_REJECTED', 'Guarantor Rejected'),
        ('PENDING_COMMITTEE', 'Pending Committee Consensus'),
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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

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