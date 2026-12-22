# -*- coding: utf-8 -*-
"""Fonctions ORM pretes a brancher sur les vues du tableau de bord existant."""
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from .models import Alerte, Client, Produit, Vente, Depense, MouvementStock


def indicateurs():
    ventes = Vente.objects.aggregate(ca=Sum("total_ht"), nombre=Count("id"))
    return {
        "chiffre_affaires_brut_fcfa": ventes["ca"] or 0,
        "nombre_ventes": ventes["nombre"],
        "nombre_clients": Client.objects.count(),
        "nombre_produits": Produit.objects.count(),
        "nombre_alertes": Alerte.objects.count(),
        "depenses_fcfa": Depense.objects.aggregate(total=Sum("montant"))["total"] or 0,
    }


def ventes_mensuelles():
    return list(
        Vente.objects.annotate(mois=TruncMonth("date_vente"))
        .values("mois")
        .annotate(chiffre_affaires=Sum("total_ht"), nombre=Count("id"))
        .order_by("mois")
    )


def stocks_par_agence():
    return list(
        MouvementStock.objects.values("agence__nom", "produit__reference", "produit__designation")
        .annotate(stock_disponible=Sum("quantite_signee"))
        .order_by("agence__nom", "produit__reference")
    )
