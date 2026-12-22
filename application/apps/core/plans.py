"""Suivi des décisions sur des fenêtres de même longueur, distinct des prévisions."""
from datetime import timedelta
from decimal import Decimal
from django import forms
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404,redirect
from django.utils import timezone
from services.analytics.kpis import compute_kpis
from .models import ActionPlan

LABELS={'revenue':'Chiffre d’affaires','expenses':'Dépenses','margin':'Marge brute','estimated_result':'Résultat estimé'}
DAY=timedelta(days=1)


def measure(company,metric,category,end,days):
    k=compute_kpis(company,end,days)
    value=k[metric]
    if metric=='expenses':
        if category:
            value=company.expenses.filter(category=category,date__range=(k['start'],end)).aggregate(v=Sum('amount'))['v']
        elif not k['quality']['expense_count']:
            value=None
    elif (not k['orders'] or (metric=='margin' and k['quality']['cost_checks'])
          or (metric=='estimated_result' and not k['result_ready'])):
        value=None
    return (Decimal(str(value)).quantize(Decimal('.01')) if value is not None else None,k['orders'])


class PlanForm(forms.Form):
    action=forms.CharField(max_length=240,label='Action à réaliser')
    owner=forms.CharField(max_length=100,label='Responsable')
    metric=forms.ChoiceField(choices=list(LABELS.items()),label='Indicateur à suivre')
    category=forms.ChoiceField(required=False,label='Poste de dépenses éventuel')
    target=forms.DecimalField(max_digits=22,decimal_places=2,label='Cible en F CFA')
    recommendation=forms.IntegerField(required=False,min_value=1,max_value=2**63-1,widget=forms.HiddenInput)

    def __init__(self,company,*args,**kwargs):
        self.company=company
        super().__init__(*args,**kwargs)
        self.fields['category'].choices=[('','Ensemble des postes')]+[(c,c) for c in company.expenses.order_by('category').values_list('category',flat=True).distinct() if c]

    def clean(self):
        data=super().clean()
        if self.errors:
            return data
        if data['category'] and data['metric']!='expenses':
            raise forms.ValidationError('Choisissez Dépenses pour suivre un poste particulier.')
        self.start=timezone.localdate()+DAY
        self.base,self.orders=measure(self.company,data['metric'],data['category'],self.start-DAY,self.company.period_days)
        if self.base is None:
            raise forms.ValidationError('La valeur initiale est indisponible. Complétez les données de la période.')
        if data['metric']=='expenses':
            if not 0<=data['target']<self.base:
                raise forms.ValidationError(f'Choisissez une cible positive ou nulle sous le montant initial de {self.base:,.0f} F CFA.')
        elif data['target']<=self.base:
            raise forms.ValidationError(f'Choisissez une cible supérieure à la valeur initiale de {self.base:,.0f} F CFA.')
        return data

    @transaction.atomic
    def record(self,user):
        values=dict(self.cleaned_data)
        pk=values.pop('recommendation',None)
        rec=None
        if pk:
            rec=get_object_or_404(self.company.recommendations.select_for_update(),pk=pk,period_days=self.company.period_days)
            rec.status='accepted'
            rec.save(update_fields=['status','updated_at'])
        return ActionPlan.objects.create(company=self.company,author=user,recommendation=rec,
                start=self.start,days=self.company.period_days,baseline=self.base,baseline_orders=self.orders,**values)


def review(company):
    today=timezone.localdate()
    for plan in company.plans.filter(days=company.period_days).order_by('closed','-pk'):
        plan.label=LABELS[plan.metric]
        plan.end=plan.start+(plan.days-1)*DAY
        plan.before=plan.start-plan.days*DAY
        plan.until=plan.start-DAY
        plan.measured=False
        if today>plan.end:
            value,orders=measure(company,plan.metric,plan.category,plan.end,plan.days)
            plan.orders=orders
            if value is not None:
                plan.measured=True
                plan.value=value
                plan.change=value-plan.baseline
                plan.progress=100*plan.change/(plan.target-plan.baseline)
                plan.outcome='Cible atteinte' if plan.progress>=100 else 'Cible non atteinte'
            else:
                plan.outcome='Données finales à compléter'
        else:
            plan.outcome='En observation' if today>=plan.start else 'Démarrage demain'
        yield plan
