from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator

class TimeStamped(models.Model):
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta: abstract=True

def normalized_name(value):
    from unicodedata import normalize
    return ' '.join(normalize('NFKC',value).split()).casefold()


class Company(TimeStamped):
    closed_weekdays=models.JSONField(default=list,blank=True)
    closed_dates=models.JSONField(default=list,blank=True)
    period_days=30  # valeur par défaut, remplacée sur l’instance de chaque requête
    name_key=models.CharField(max_length=540,unique=True,null=True,editable=False)
    def save(self,*args,**kwargs):
        fields=kwargs.get('update_fields')
        if fields is None or 'name' in fields:
            self.name=' '.join(self.name.split())
            self.name_key=normalized_name(self.name)
            if fields is not None:
                kwargs['update_fields']=set(fields)|{'name_key'}
        super().save(*args,**kwargs)

    is_demo=models.BooleanField(default=False, editable=False)
    name=models.CharField(max_length=180, unique=True)
    sector=models.CharField(max_length=120, blank=True)
    size=models.CharField('Statut juridique', max_length=50, blank=True, default='')
    location=models.CharField(max_length=120, default='Sénégal')
    currency=models.CharField(max_length=10, default='XOF')
    sales_drop_threshold=models.FloatField(default=10)
    stock_alert_threshold=models.IntegerField(default=10)
    def __str__(self): return self.name

class Membership(TimeStamped):
    ROLES=[('admin','Administrateur'),('director','Dirigeant / Directeur'),('manager','Manager'),('analyst','Analyste'),('employee','Employé')]
    user=models.ForeignKey(User,on_delete=models.CASCADE,related_name='memberships')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='memberships')
    role=models.CharField(max_length=20,choices=ROLES,default='employee')
    is_active=models.BooleanField(default=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['user','company'],name='uniq_user_company')]
    def __str__(self): return f'{self.user.username} · {self.company.name}'

class Category(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='categories')
    name=models.CharField(max_length=120)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','name'],name='uniq_category_company')]
    def __str__(self): return self.name

class Product(TimeStamped):
    unit=models.CharField(max_length=50,blank=True,default='')
    import_job=models.ForeignKey('ImportJob',null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='products')
    category=models.ForeignKey(Category,on_delete=models.SET_NULL,null=True,blank=True,related_name='products')
    sku=models.CharField(max_length=40)
    name=models.CharField(max_length=160)
    sale_price=models.DecimalField(max_digits=14,decimal_places=2,default=0)
    cost_price=models.DecimalField(max_digits=14,decimal_places=2,default=0)
    active=models.BooleanField(default=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['company','sku'],name='uniq_sku_company')]
        indexes=[models.Index(fields=['company','name'],name='core_produc_company_9cc018_idx')]
    def __str__(self): return self.name

class Customer(TimeStamped):
    import_job=models.ForeignKey('ImportJob',null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='customers')
    code=models.CharField(max_length=40)
    name=models.CharField(max_length=160)
    phone=models.CharField(max_length=40,blank=True)
    email=models.EmailField(blank=True)
    city=models.CharField(max_length=100,blank=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','code'],name='uniq_customer_company')]
    def __str__(self): return self.name

class Supplier(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='suppliers')
    name=models.CharField(max_length=160)
    phone=models.CharField(max_length=40,blank=True)
    def __str__(self): return self.name

class Sale(TimeStamped):
    import_job=models.ForeignKey('ImportJob',null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='sales')
    customer=models.ForeignKey(Customer,on_delete=models.SET_NULL,null=True,blank=True,related_name='sales')
    reference=models.CharField(max_length=60)
    date=models.DateField(db_index=True)
    status=models.CharField(max_length=30,default='completed')
    channel=models.CharField(max_length=50,default='Boutique')
    total=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    cost_total=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['company','reference'],name='uniq_sale_ref_company')]
        indexes=[models.Index(fields=['company','date'],name='core_sale_company_9e5cd8_idx')]
    @property
    def margin(self): return self.total-self.cost_total

class SaleLine(models.Model):
    historical_verified=models.BooleanField(default=True)
    sale=models.ForeignKey(Sale,on_delete=models.CASCADE,related_name='lines')
    product=models.ForeignKey(Product,on_delete=models.PROTECT,related_name='sale_lines')
    quantity=models.PositiveIntegerField(default=1)
    unit_price=models.DecimalField(max_digits=14,decimal_places=2)
    unit_cost=models.DecimalField(max_digits=14,decimal_places=2)

class Purchase(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='purchases')
    supplier=models.ForeignKey(Supplier,on_delete=models.SET_NULL,null=True,blank=True,related_name='purchases')
    reference=models.CharField(max_length=60)
    date=models.DateField(db_index=True)
    total=models.DecimalField(max_digits=16,decimal_places=2,default=0)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','reference'],name='uniq_purchase_ref_company')]

class PurchaseLine(models.Model):
    purchase=models.ForeignKey(Purchase,on_delete=models.CASCADE,related_name='lines')
    product=models.ForeignKey(Product,on_delete=models.PROTECT,related_name='purchase_lines')
    quantity=models.PositiveIntegerField(default=1)
    unit_cost=models.DecimalField(max_digits=14,decimal_places=2)

class Stock(TimeStamped):
    import_job=models.ForeignKey('ImportJob',null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='stocks')
    product=models.ForeignKey(Product,on_delete=models.CASCADE,related_name='stocks')
    quantity=models.IntegerField(default=0)
    min_quantity=models.IntegerField(default=10)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','product'],name='uniq_stock_product_company')]

class StockMovement(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='stock_movements')
    product=models.ForeignKey(Product,on_delete=models.CASCADE,related_name='movements')
    date=models.DateField(db_index=True)
    movement_type=models.CharField(max_length=20,choices=[('in','Entrée'),('out','Sortie'),('adjustment','Ajustement')])
    quantity=models.IntegerField()
    reason=models.CharField(max_length=180,blank=True)

class Expense(TimeStamped):
    import_job=models.ForeignKey('ImportJob',null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='expenses')
    date=models.DateField(db_index=True)
    category=models.CharField(max_length=100)
    label=models.CharField(max_length=180)
    amount=models.DecimalField(max_digits=16,decimal_places=2)
    class Meta: indexes=[models.Index(fields=['company','date'],name='core_expens_company_84595e_idx')]

class Objective(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='objectives')
    name=models.CharField(max_length=160)
    period_start=models.DateField()
    period_end=models.DateField()
    target_value=models.DecimalField(max_digits=16,decimal_places=2)
    actual_value=models.DecimalField(max_digits=16,decimal_places=2,default=0)

class KPI(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='kpis')
    code=models.CharField(max_length=50)
    label=models.CharField(max_length=140)
    value=models.FloatField(default=0)
    unit=models.CharField(max_length=20,blank=True)
    period_start=models.DateField()
    period_end=models.DateField()
    class Meta: indexes=[models.Index(fields=['company','code','period_end'],name='core_kpi_company_53d0d2_idx')]

class PerformanceScore(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='scores')
    date=models.DateField()
    global_score=models.FloatField(validators=[MinValueValidator(0),MaxValueValidator(100)])
    finance=models.FloatField(default=0); commercial=models.FloatField(default=0); clients=models.FloatField(default=0)
    stocks=models.FloatField(default=0); operations=models.FloatField(default=0); digital=models.FloatField(default=0); security=models.FloatField(default=0)
    explanation=models.TextField(blank=True)

class DigitalMaturityAssessment(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='maturity_assessments')
    score=models.FloatField(default=0)
    level=models.CharField(max_length=50,default='Intermédiaire')
    strengths=models.TextField(blank=True)
    weaknesses=models.TextField(blank=True)
    roadmap=models.TextField(blank=True)

class Anomaly(TimeStamped):
    period_days=models.PositiveSmallIntegerField(default=30,db_index=True)
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='anomalies')
    date=models.DateField()
    metric=models.CharField(max_length=120)
    value=models.FloatField()
    expected_value=models.FloatField(default=0)
    severity=models.CharField(max_length=20,choices=[('info','Information'),('warning','Attention'),('critical','Critique')],default='warning')
    explanation=models.TextField()
    recommended_action=models.TextField(blank=True)
    resolved=models.BooleanField(default=False)

class Forecast(TimeStamped):
    period_days=models.PositiveSmallIntegerField(default=30,db_index=True)
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='forecasts')
    indicator=models.CharField(max_length=80)
    horizon=models.PositiveIntegerField(default=30)
    model_name=models.CharField(max_length=120)
    mae=models.FloatField(default=0); rmse=models.FloatField(default=0); mape=models.FloatField(default=0)
    training_points=models.PositiveIntegerField(default=0)
    payload=models.JSONField(default=dict)

class Recommendation(TimeStamped):
    period_days=models.PositiveSmallIntegerField(default=30,db_index=True)
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='recommendations')
    priority=models.CharField(max_length=20,choices=[('high','Élevée'),('medium','Moyenne'),('low','Faible')],default='medium')
    title=models.CharField(max_length=180)
    observation=models.TextField()
    justification=models.TextField(blank=True)
    action=models.TextField()
    status=models.CharField(max_length=20,choices=[('open','À traiter'),('accepted','Acceptée'),('postponed','Reportée'),('ignored','Ignorée'),('done','Terminée')],default='open')

class Simulation(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='simulations')
    user=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    price_change=models.FloatField(default=0); volume_change=models.FloatField(default=0); cost_change=models.FloatField(default=0)
    baseline_revenue=models.FloatField(default=0); simulated_revenue=models.FloatField(default=0)
    baseline_margin=models.FloatField(default=0); simulated_margin=models.FloatField(default=0)

class Alert(TimeStamped):
    period_days=models.PositiveSmallIntegerField(default=30,db_index=True)
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='alerts')
    title=models.CharField(max_length=180)
    source=models.CharField(max_length=100,default='SEN-PERF')
    severity=models.CharField(max_length=20,choices=[('info','Information'),('warning','Attention'),('critical','Critique')],default='info')
    problem=models.TextField(); indicators=models.TextField(blank=True); risk=models.TextField(blank=True); explanation=models.TextField(blank=True); action=models.TextField(blank=True)
    is_read=models.BooleanField(default=False); resolved=models.BooleanField(default=False)
    code=models.CharField(max_length=60,blank=True,default='',db_index=True)
    detected_at=models.DateTimeField(null=True,blank=True)
    resolved_at=models.DateTimeField(null=True,blank=True)

class Notification(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='notifications')
    user=models.ForeignKey(User,on_delete=models.CASCADE,related_name='senperf_notifications')
    title=models.CharField(max_length=180); message=models.TextField(); is_read=models.BooleanField(default=False)

class Report(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='reports')
    period_start=models.DateField(); period_end=models.DateField(); title=models.CharField(max_length=180); summary=models.TextField(blank=True)
    pdf_archive = models.BinaryField(null=True, editable=False)

class ImportJob(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='imports')
    user=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    dataset_type=models.CharField(max_length=30)
    filename=models.CharField(max_length=255)
    rows_total=models.PositiveIntegerField(default=0); rows_valid=models.PositiveIntegerField(default=0)
    duplicates=models.PositiveIntegerField(default=0); missing_values=models.PositiveIntegerField(default=0); outliers=models.PositiveIntegerField(default=0)
    quality_score=models.FloatField(default=0); status=models.CharField(max_length=30,default='completed'); details=models.JSONField(default=dict)
    sheet=models.CharField(max_length=120,blank=True,default='')
    batch=models.CharField(max_length=40,blank=True,default='',db_index=True)
    stage=models.CharField(max_length=30,blank=True,default='')
    progress_done=models.PositiveIntegerField(default=0); progress_total=models.PositiveIntegerField(default=0)
    mode=models.CharField(max_length=20,blank=True,default='ajouter')

class ColumnAssociation(TimeStamped):
    """Association colonne du fichier -> champ, mémorisée pour pré-remplir les imports suivants."""
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='column_associations')
    dataset_type=models.CharField(max_length=30); field=models.CharField(max_length=40); header_slug=models.CharField(max_length=120)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','dataset_type','field'],name='uniq_column_association')]

class UserPreference(TimeStamped):
    """Préférences isolées par utilisateur, contrôlées par preferences.validate_preferences."""
    user=models.OneToOneField(User,on_delete=models.CASCADE,related_name='senperf_preference')
    configuration=models.JSONField(default=dict)
    def clean(self):
        from .preferences import validate_preferences
        self.configuration=validate_preferences(self.configuration)
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)

class IdentifiantConnexion(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='identifiant_connexion')
    valeur = models.CharField(max_length=80, unique=True)

class SecoursCompte(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    nonce = models.UUIDField()


class ConfirmationEnAttente(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    destinataire = models.EmailField()
    origine = models.URLField()
    bail = models.DateTimeField(null=True)
    prochain_essai = models.DateTimeField(db_index=True)
    tentatives = models.PositiveIntegerField(default=0)


class Conversation(TimeStamped):
    user=models.ForeignKey(User,on_delete=models.CASCADE)
    company=models.ForeignKey(Company,on_delete=models.CASCADE)
    title=models.CharField(max_length=100)
    restricted=models.BooleanField(default=False)
    legacy=models.JSONField(default=list,blank=True)

    class Meta:
        indexes=[models.Index(fields=['user','company','-updated_at'])]


class ChatTurn(models.Model):
    agent=models.JSONField(default=dict,blank=True)
    conversation=models.ForeignKey(Conversation,related_name='turns',on_delete=models.CASCADE)
    sent_at=models.DateTimeField(auto_now_add=True)
    request_id=models.UUIDField(unique=True,null=True)
    question=models.CharField(max_length=500)
    answer=models.TextField()
    source=models.TextField(blank=True)
    mode=models.CharField(max_length=80,blank=True)
    days=models.PositiveIntegerField(null=True)


class ActionPlan(TimeStamped):
    company=models.ForeignKey(Company,on_delete=models.CASCADE,related_name='plans')
    author=models.ForeignKey(User,on_delete=models.SET_NULL,null=True)
    recommendation=models.ForeignKey(Recommendation,on_delete=models.SET_NULL,null=True)
    action=models.CharField(max_length=240)
    owner=models.CharField(max_length=100)
    metric=models.CharField(max_length=20)
    category=models.CharField(max_length=100,blank=True)
    baseline=models.DecimalField(max_digits=22,decimal_places=2)
    baseline_orders=models.PositiveIntegerField()
    target=models.DecimalField(max_digits=22,decimal_places=2)
    start=models.DateField()
    days=models.PositiveSmallIntegerField()
    closed=models.BooleanField(default=False)


class SecondFactor(models.Model):
    user=models.OneToOneField(User,on_delete=models.CASCADE)
    salt=models.CharField(max_length=64)
    last_step=models.BigIntegerField(default=-1)
