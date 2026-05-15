from django.contrib import admin

from core.models import Currency, DetailedTransactionLog, PaymentClearance

admin.site.register(Currency)
admin.site.register(DetailedTransactionLog)
admin.site.register(PaymentClearance)
