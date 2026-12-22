from django.contrib import admin
from .models import *
for model in [Company,Membership,Category,Product,Customer,Supplier,Sale,SaleLine,Purchase,PurchaseLine,Stock,StockMovement,Expense,Objective,KPI,PerformanceScore,DigitalMaturityAssessment,Anomaly,Forecast,Recommendation,Simulation,Alert,Notification,Report,ImportJob]:
    admin.site.register(model)
admin.site.site_header='SEN-PERF AI · Administration'
admin.site.site_title='SEN-PERF AI'
admin.site.index_title='Pilotage et maintenance'

