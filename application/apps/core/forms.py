from django import forms
class ImportForm(forms.Form):
    TYPES=[('products','Produits'),('customers','Clients'),('stock','État des stocks'),('sales','Ventes'),('sale_customers','Clients des ventes'),('expenses','Dépenses')]
    dataset_type=forms.ChoiceField(choices=TYPES,label='Type de données')
    file=forms.FileField(label='Fichier à vérifier', widget=forms.ClearableFileInput(attrs={
        'accept': '.csv,.tsv,.txt,.xlsx,.xls,.ods,.json,.xml'}))
    def clean_file(self):
        from .importing import validate_upload
        f=self.cleaned_data['file']
        validate_upload(f)
        return f

class ForecastForm(forms.Form):
    indicator=forms.ChoiceField(choices=[('revenue','Chiffre d’affaires')],label='Indicateur',initial='revenue')
    horizon=forms.TypedChoiceField(label='Période à prévoir',choices=[(7,'7 jours'),(14,'14 jours'),(30,'30 jours'),(60,'60 jours'),(90,'90 jours')],coerce=int,initial=30)
class SimulationForm(forms.Form):
    price_change=forms.FloatField(widget=forms.NumberInput(attrs={'step':'any'}),label='Variation du prix (%)',initial=5,min_value=-80,max_value=200)
    volume_change=forms.FloatField(widget=forms.NumberInput(attrs={'step':'any'}),label='Variation du volume (%)',initial=0,min_value=-80,max_value=300)
    cost_change=forms.FloatField(widget=forms.NumberInput(attrs={'step':'any'}),label='Variation des coûts (%)',initial=0,min_value=-80,max_value=300)

from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm
from .models import Company, Product, IdentifiantConnexion

class ConnexionForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Identifiant ou adresse e-mail'

    def clean_username(self):
        identifiant = self.cleaned_data['username']
        # Les nouveaux comptes utilisent une adresse enregistrée en minuscules.
        # Un identifiant déjà existant garde la priorité avec sa casse exacte.
        if '@' in identifiant and identifiant != identifiant.lower():
            if not User.objects.filter(username=identifiant).exists():
                return identifiant.lower()
        if '@' not in identifiant:
            alias = IdentifiantConnexion.objects.filter(valeur=identifiant.lower()).select_related('user').first()
            if alias and not User.objects.filter(username=identifiant).exists():
                return alias.user.username
        return identifiant


class RegisterForm(UserCreationForm):
    """Inscription sans champ « nom d'utilisateur » : l'identifiant de connexion est l'email."""
    email=forms.EmailField(required=True,label='Adresse e-mail',max_length=150)
    first_name=forms.CharField(required=True,label='Prénom')
    last_name=forms.CharField(required=True,label='Nom')
    class Meta(UserCreationForm.Meta):
        model=User
        fields=('first_name','last_name','email','password1','password2')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Les règles du mot de passe ne sont pas affichées d'avance : elles n'apparaissent
        # que si l'une d'elles est enfreinte (aide en direct côté navigateur, erreurs à l'envoi).
        for name in ('password1','password2'):
            self.fields[name].help_text=''
        for name,token in (('first_name','given-name'),('last_name','family-name'),('email','email')):
            self.fields[name].widget.attrs['autocomplete']=token
    def clean_email(self):
        email=self.cleaned_data['email'].strip().lower()
        from django.db.models.functions import Trim
        from django.db.models import Q
        if User.objects.annotate(login_trim=Trim('username'),mail_trim=Trim('email')).filter(Q(login_trim__iexact=email)|Q(mail_trim__iexact=email)).exists():
            raise forms.ValidationError('Un compte existe déjà avec cette adresse email.')
        self.instance.username=email
        return email

SECTEURS_ACTIVITE=['Commerce alimentaire (boutique, épicerie)', 'Commerce de gros et distribution alimentaire', 'Restauration et hôtellerie', 'Boulangerie et pâtisserie', 'Agriculture et agroalimentaire', 'Commerce général (hors alimentaire)', 'Industrie et production', 'Bâtiment et travaux publics', 'Transport et logistique', 'Services aux entreprises', 'Technologies et numérique', 'Santé', 'Éducation et formation', 'Autre']

STATUTS_JURIDIQUES=[
    ('Entreprise individuelle','Entreprise individuelle'),
    ('SARL','SARL (société à responsabilité limitée)'),
    ('SARLU','SARLU (SARL à associé unique)'),
    ('SA','SA (société anonyme)'),
    ('SAS','SAS (société par actions simplifiée)'),
    ('SASU','SASU (SAS à associé unique)'),
    ('SNC','SNC (société en nom collectif)'),
    ('GIE','GIE (groupement d’intérêt économique)'),
    ('Coopérative','Société coopérative'),
    ('Association','Association'),
    ('Autre','Autre statut'),
]

REGIONS="Dakar Diourbel Fatick Kaffrine Kaolack Kédougou Kolda Louga Matam Saint-Louis Sédhiou Tambacounda Thiès Ziguinchor".split()

class CompanyForm(forms.ModelForm):
    location=forms.ChoiceField(label="Région",choices=[('',"Choisir une région")]+[(r,r) for r in REGIONS])
    def clean_name(self):
        from .models import normalized_name
        name=' '.join(self.cleaned_data['name'].split())
        if Company.objects.exclude(pk=self.instance.pk).filter(name_key=normalized_name(name)).exists():
            raise forms.ValidationError("Une entreprise porte déjà ce nom.")
        return name

    size=forms.ChoiceField(label='Statut juridique',choices=[('','Choisir un statut juridique')]+STATUTS_JURIDIQUES)
    sector=forms.ChoiceField(label='Secteur d’activité',choices=[('','Choisir un secteur')]+[(x,x) for x in SECTEURS_ACTIVITE])
    class Meta:
        model=Company
        fields=('name','sector','size','location')
        labels={'name':'Nom de l’entreprise','sector':'Secteur','location':'Région'}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Une entreprise créée avant l'ajout de cette liste peut porter une ancienne valeur (« PME ») :
        # on la propose telle quelle pour ne pas bloquer l'enregistrement des autres paramètres.
        actuel=(self.instance.size or '').strip() if self.instance and self.instance.pk else ''
        if actuel and actuel not in dict(STATUTS_JURIDIQUES):
            self.fields['size'].choices=list(self.fields['size'].choices)+[(actuel,actuel)]
        ancien_secteur=(self.instance.sector or '').strip() if self.instance and self.instance.pk else ''
        if ancien_secteur and ancien_secteur not in SECTEURS_ACTIVITE:
            self.fields['sector'].choices=list(self.fields['sector'].choices)+[(ancien_secteur,ancien_secteur)]
        if not (self.instance and self.instance.pk):
            self.initial['size']=''

class StockUpdateForm(forms.Form):
    product=forms.ModelChoiceField(queryset=Product.objects.none(), label='Produit')
    movement_type=forms.ChoiceField(choices=[('in','Entrée de stock'),('out','Sortie de stock'),('adjustment','Définir la quantité réelle')],label='Opération')
    quantity=forms.IntegerField(min_value=0,max_value=1000000,label='Quantité')
    min_quantity=forms.IntegerField(min_value=0, max_value=1000000, required=False,
        label='Nouveau seuil (facultatif)', help_text='Laissez ce champ vide pour conserver le seuil actuel.')
    reason=forms.CharField(max_length=180,required=False,label='Justification')
    def __init__(self,*args,company=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['product'].empty_label='Choisir un produit'
        if company is not None:
            self.fields['product'].queryset=Product.objects.filter(company=company,active=True).order_by('name')
    def clean(self):
        data=super().clean()
        if data.get('movement_type') in ('in','out') and data.get('quantity') == 0:
            self.add_error('quantity','La quantité doit être supérieure à zéro pour une entrée ou une sortie.')
        return data


from django.utils import timezone
from django.forms import formset_factory
from .models import Category, Customer, Expense, Objective

class ProductEntryForm(forms.ModelForm):
    initial_stock=forms.IntegerField(label='Stock initial',min_value=0,max_value=1000000,initial=0)
    min_quantity=forms.IntegerField(label='Seuil de réapprovisionnement',min_value=0,max_value=1000000)
    class Meta:
        model=Product
        fields=('sku','name','category','sale_price','cost_price')
        labels={'sku':'Référence','name':'Nom du produit','category':'Catégorie','sale_price':'Prix de vente (F CFA)','cost_price':'Coût d’achat (F CFA)'}
    def __init__(self,*args,company=None,**kwargs):
        super().__init__(*args,**kwargs);self.company=company
        self.fields['category'].queryset=Category.objects.filter(company=company)
        if company is not None:
            self.fields['min_quantity'].initial = company.stock_alert_threshold
        for key in ('sale_price','cost_price'):self.fields[key].min_value=0
        self.fields['category'].empty_label='Choisir une catégorie (facultatif)'
        self.fields['category'].required=False
        if self.instance.pk:
            # À la modification, le stock se gère dans la page Stocks.
            del self.fields['initial_stock']; del self.fields['min_quantity']
    def clean_sku(self):
        value=self.cleaned_data['sku'].strip()
        duplicates=Product.objects.filter(company=self.company,sku=value)
        if self.instance.pk: duplicates=duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():raise forms.ValidationError('Cette référence existe déjà.')
        return value
    def clean(self):
        data=super().clean()
        for key in ('sale_price','cost_price'):
            if data.get(key) is not None and data[key]<0:self.add_error(key,'Le montant doit être positif ou nul.')
        return data

class SaleEntryForm(forms.Form):
    reference=forms.CharField(label='Référence de vente',max_length=60)
    date=forms.DateField(label='Date',initial=timezone.localdate,widget=forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d'))
    customer=forms.ModelChoiceField(label='Client (facultatif)',queryset=Customer.objects.none(),required=False)
    channel=forms.ChoiceField(label='Canal',choices=[(v,v) for v in ('Boutique','WhatsApp','Téléphone','Réseaux sociaux','Site internet','Autre')])
    def __init__(self,*args,company=None,**kwargs):
        super().__init__(*args,**kwargs);self.fields['customer'].queryset=Customer.objects.filter(company=company).order_by('name')
        self.fields['customer'].empty_label='Client de passage'
    def clean_date(self):
        value=self.cleaned_data['date']
        if value>timezone.localdate():raise forms.ValidationError('Une vente réalisée ne peut pas être datée dans le futur.')
        return value

class SaleItemForm(forms.Form):
    product=forms.ModelChoiceField(label='Produit',queryset=Product.objects.none())
    quantity=forms.IntegerField(label='Quantité',min_value=1,max_value=1000000,initial=1)
    unit_price=forms.DecimalField(label='Prix unitaire (F CFA)',min_value=0,max_digits=14,decimal_places=2)
    def __init__(self,*args,company=None,**kwargs):
        super().__init__(*args,**kwargs);self.fields['product'].queryset=Product.objects.filter(company=company,active=True).order_by('name')
        self.fields['product'].empty_label='Choisir un produit'
SaleItems=formset_factory(SaleItemForm,extra=0,can_delete=True,min_num=1,validate_min=True,max_num=50,validate_max=True,absolute_max=60)

class ExpenseEntryForm(forms.ModelForm):
    class Meta:
        model=Expense
        fields=('date','category','label','amount')
        labels={'date':'Date','category':'Catégorie','label':'Libellé','amount':'Montant (F CFA)'}
        widgets={'date':forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d')}
    def clean_amount(self):
        value=self.cleaned_data['amount']
        if value<=0:raise forms.ValidationError('Le montant doit être supérieur à zéro.')
        return value

class ObjectiveEntryForm(forms.ModelForm):
    class Meta:
        model=Objective
        fields=('name','period_start','period_end','target_value','actual_value')
        labels={'name':'Nom de l’objectif','period_start':'Début','period_end':'Fin','target_value':'Cible','actual_value':'Réalisation déclarée'}
        widgets={key:forms.DateInput(attrs={'type':'date'},format='%Y-%m-%d') for key in ('period_start','period_end')}
    def clean(self):
        data=super().clean()
        if data.get('period_start') and data.get('period_end') and data['period_end']<data['period_start']:self.add_error('period_end','La fin doit suivre le début.')
        if data.get('target_value') is not None and data['target_value']<=0:self.add_error('target_value','La cible doit être supérieure à zéro.')
        if data.get('actual_value') is not None and data['actual_value']<0:self.add_error('actual_value','La réalisation ne peut pas être négative.')
        return data


MATURITY_AXES=[('tools','Outils numériques','Les opérations courantes sont-elles gérées avec des outils structurés ?'),('data','Qualité des données','Les données sont-elles vérifiées et régulièrement mises à jour ?'),('automation','Automatisation','Les tâches répétitives sont-elles automatisées et surveillées ?'),('security','Pratiques de sécurité','Les accès, sauvegardes et mises à jour sont-ils suivis ?'),('customer','Relation client','Les demandes et le suivi client sont-ils centralisés ?'),('analytics','Pilotage par les données','Les indicateurs sont-ils examinés pour décider et suivre les actions ?')]
class MaturityForm(forms.Form):
    evidence=forms.CharField(label='Exemples et éléments justificatifs',widget=forms.Textarea(attrs={'rows':4}),max_length=3000,help_text='Décrivez vos pratiques. Cette évaluation repose sur vos déclarations.')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        questions={'tools':'Outils structurés ?', 'data':'Données vérifiées ?', 'automation':'Tâches automatisées ?',
                   'security':'Accès surveillés ?', 'customer':'Demandes suivies ?', 'analytics':'Indicateurs revus ?'}
        for key,label,help_text in MATURITY_AXES:
            self.fields[key]=forms.TypedChoiceField(label=questions[key],help_text=help_text,coerce=int,choices=[('','Choisir un niveau'),(0,'Absent'),(1,'Partiel / occasionnel'),(2,'Structuré et régulier')])


class ModificationMotDePasseForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['old_password'].label = 'Mot de passe actuel'
        self.fields['new_password2'].label = 'Confirmez le nouveau mot de passe'
        for champ in self.fields.values():
            champ.help_text = ''

    def validate_password_for_user(self, user, password_field_name='new_password1'):
        # La règle concerne le nouveau mot de passe, la concordance concerne sa confirmation.
        super().validate_password_for_user(user, 'new_password1')


class ClientForm(forms.ModelForm):
    code = forms.CharField(required=False, max_length=40, label='Code client', widget=forms.TextInput(attrs={'placeholder':'Généré si vide'}))
    class Meta:
        model = Customer
        fields = ('name','code','phone','email','city')
        labels = {'name':'Nom ou raison sociale','phone':'Téléphone','email':'Adresse e-mail','city':'Ville'}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.company = company

    def clean_code(self):
        from secrets import token_hex
        code = self.cleaned_data['code'] or 'CL-' + token_hex(5).upper()
        if self.instance.company.customers.filter(code__iexact=code).exists():
            raise forms.ValidationError('Ce code existe déjà dans votre entreprise.')
        return code
