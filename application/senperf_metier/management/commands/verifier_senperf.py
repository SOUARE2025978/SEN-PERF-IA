# -*- coding: utf-8 -*-
from django.core.management.base import BaseCommand
from django.db.models import Sum
from senperf_metier.models import (
    Entreprise, Agence, Client, Fournisseur, Produit, Vente,
    Achat, LigneVente, MouvementStock, Alerte,
)


class Command(BaseCommand):
    help = "Affiche un bilan des donnees de SEN-PERF AI depuis la base Django."

    def handle(self, *args, **options):
        for nom, modele in [
            ("Entreprises", Entreprise), ("Agences", Agence),
            ("Clients", Client), ("Fournisseurs", Fournisseur),
            ("Produits", Produit), ("Ventes", Vente),
            ("Achats", Achat), ("Lignes de vente", LigneVente),
            ("Mouvements de stock", MouvementStock), ("Alertes", Alerte),
        ]:
            self.stdout.write(f"{nom:<24} : {modele.objects.count():>8}")
        brut = Vente.objects.aggregate(s=Sum("total_ht"))["s"] or 0
        self.stdout.write(f"Chiffre d'affaires brut : {brut:,.0f} F CFA".replace(",", "."))
