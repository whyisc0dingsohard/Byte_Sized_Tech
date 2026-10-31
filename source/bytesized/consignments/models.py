from django.db import models


class Consignment(models.Model):#INCOMPLETE FOR NOW
    CONDITION_CHOICES = [
        ("new", "New"),
        ("lightly_used", "Lightly used"),
        ("used", "Used"),
        ("malfunction", "Malfunction"),
    ]
    HANDOVER_METHOD_CHOICES = [
        ("drop_off", "Drop off"),
        ("pick_up", "Pick up"),
    ]
    HANDOVER_TIMESLOT_CHOICES = [
        ("08:00-10:00", "8:00 AM - 10:00 AM"),
        ("10:00-12:00", "10:00 AM - 12:00 PM"),
        ("12:00-14:00", "12:00 PM - 2:00 PM"),
        ("14:00-16:00", "2:00 PM - 4:00 PM"),
        ("16:00-18:00", "4:00 PM - 6:00 PM"),
    ]
    STATUS_CHOICES = [ #INCOMLETE FOR NOW, ADDING AS NEEDED
        ("agreed", "Agreed"),
    ]

    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT)
    category = models.ForeignKey("catalogue.Category", on_delete=models.PROTECT)
    brand = models.CharField(max_length=50)
    model_name = models.CharField(max_length=100)
    specs = models.JSONField(default=dict)
    been_repairs = models.BooleanField(default=False)
    warranty_months_round_down = models.IntegerField(
        default=0,
        blank=True
    )
    condition = models.CharField(max_length=13, choices=CONDITION_CHOICES)
    suggested_price = models.DecimalField(max_digits=10, decimal_places=2)
    agreed_price = models.DecimalField(max_digits=10, decimal_places=2)
    commission_rate = models.DecimalField(max_digits=3, decimal_places=2) #INCOMPLETE FOR NOW
    handover_method = models.CharField(
        max_length=8,
        choices=HANDOVER_METHOD_CHOICES,
    )
    handover_timeslot = models.CharField(
        max_length=11,
        choices=HANDOVER_TIMESLOT_CHOICES,
    )
    pickup_address = models.TextField(blank=True)
    status = models.CharField( #IMCOMPLETE FOR NOW
        max_length=6,
        choices=STATUS_CHOICES,
        default="agreed",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    received_at = models.DateTimeField(null=True, blank=True)
