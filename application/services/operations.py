"""Opérations atomiques, montants décimaux et isolation des entreprises."""
from decimal import Decimal
from django.db import transaction
from django.db.models import F
from django.core.exceptions import ValidationError
from apps.core.models import Sale, SaleLine, Stock, StockMovement, Product
from services.analytics.dashboard import clear_company_dashboard

@transaction.atomic
def record_sale(company, header, lines):
    if not lines:
        raise ValidationError('Ajoutez au moins un article.')
    if Sale.objects.filter(company=company, reference=header['reference']).exists():
        raise ValidationError('Cette référence de vente existe déjà.')
    # Ordre stable des verrous ; lignes regroupées par produit pour le contrôle du stock.
    quantities={}
    products={obj.pk:obj for obj in Product.objects.select_for_update().filter(company=company,pk__in=sorted({line['product'].pk for line in lines})).order_by('pk')}
    lines=[dict(line,product=products.get(line['product'].pk,line['product']),unit_price=Decimal(str(line['unit_price']))) for line in lines]
    for line in lines:
        product=line['product']
        if line['quantity']<=0 or not line['unit_price'].is_finite():raise ValidationError('Quantité ou prix invalide.')
        if product.company_id != company.pk or not product.active:
            raise ValidationError('Produit indisponible dans cette entreprise.')
        quantities[product.pk]=quantities.get(product.pk,0)+line['quantity']
    customer=header.get('customer')
    if customer and customer.company_id != company.pk:
        raise ValidationError('Client non autorisé.')
    stocks={s.product_id:s for s in Stock.objects.select_for_update().filter(company=company,product_id__in=sorted(quantities)).order_by('product_id')}
    for pk,quantity in quantities.items():
        if pk not in stocks:
            raise ValidationError(f'{products[pk].name} : inventaire à renseigner avant la vente.')
        if stocks[pk].quantity < quantity:
            raise ValidationError(f'{products[pk].name} : {quantity} unités demandées, {stocks[pk].quantity} disponibles.')
    sale=Sale.objects.create(company=company,**header)
    total=Decimal('0');cost=Decimal('0')
    for line in lines:
        product=line['product'];quantity=line['quantity'];price=line['unit_price']
        if price<0:
            raise ValidationError('Le prix ne peut pas être négatif.')
        SaleLine.objects.create(sale=sale,product=product,quantity=quantity,unit_price=price,unit_cost=product.cost_price)
        total+=price*quantity;cost+=Decimal(str(product.cost_price))*quantity
    for pk,quantity in quantities.items():
        # Décrément conditionnel : protège également contre une concurrence sans verrou de ligne SQLite.
        changed=Stock.objects.filter(pk=stocks[pk].pk,quantity__gte=quantity).update(quantity=F('quantity')-quantity)
        if changed!=1:
            raise ValidationError('Le stock vient de changer. Réessayez après actualisation.')
        StockMovement.objects.create(company=company,product_id=pk,date=header['date'],movement_type='out',quantity=-quantity,reason=f"Vente {sale.reference}")
    sale.total=total;sale.cost_total=cost;sale.save(update_fields=['total','cost_total','updated_at'])
    transaction.on_commit(lambda:clear_company_dashboard(company.pk))
    return sale


@transaction.atomic
def cancel_sale(company, sale_id, today=None):
    """Annule une vente terminée : statut « cancelled » et réintégration des articles au stock."""
    from django.utils import timezone
    sale = Sale.objects.select_for_update().filter(company=company, pk=sale_id).first()
    if sale is None:
        raise ValidationError('Vente introuvable.')
    if sale.status == 'cancelled':
        raise ValidationError('Cette vente est déjà annulée.')
    restored = {}
    for line in sale.lines.select_related('product'):
        restored[line.product_id] = restored.get(line.product_id, 0) + line.quantity
    day = today or timezone.localdate()
    for product_id, quantity in sorted(restored.items()):
        stock = Stock.objects.select_for_update().filter(company=company, product_id=product_id).first()
        if stock is not None:
            Stock.objects.filter(pk=stock.pk).update(quantity=F('quantity') + quantity)
        StockMovement.objects.create(company=company, product_id=product_id, date=day, movement_type='in',
                                     quantity=quantity, reason=f'Annulation de la vente {sale.reference}')
    sale.status = 'cancelled'
    sale.save(update_fields=['status', 'updated_at'])
    transaction.on_commit(lambda: clear_company_dashboard(company.pk))
    return sale
