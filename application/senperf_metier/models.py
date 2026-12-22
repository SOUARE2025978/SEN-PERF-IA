# -*- coding: utf-8 -*-
# SEN-PERF AI - Modeles Django de la base de donnees metier
from django.db import models


class Entreprise(models.Model):
    nom = models.CharField(max_length=200)
    secteur = models.CharField(max_length=200, blank=True, default="")
    ville = models.CharField(max_length=100, blank=True, default="")
    devise = models.CharField(max_length=3, default="XOF")
    date_creation = models.DateField(null=True, blank=True)
    mention = models.TextField(blank=True, default="")

    def __str__(self):
        return self.nom

    class Meta:
        verbose_name = "Entreprise"
        verbose_name_plural = "Entreprises"


class Agence(models.Model):
    nom = models.CharField(max_length=180, unique=True)
    ville = models.CharField(max_length=100)

    def __str__(self):
        return self.nom

    class Meta:
        verbose_name_plural = "Agences"


class Categorie(models.Model):
    nom = models.CharField(max_length=120, unique=True)

    def __str__(self):
        return self.nom

    class Meta:
        verbose_name = "Catégorie"
        verbose_name_plural = "Catégories"


class Client(models.Model):
    code = models.CharField(max_length=30, unique=True)
    nom = models.CharField(max_length=180)
    type_client = models.CharField(max_length=40)
    ville = models.CharField(max_length=100)
    date_inscription = models.DateField()
    actif = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.code} - {self.nom}"

    class Meta:
        verbose_name_plural = "Clients"


class Fournisseur(models.Model):
    nom = models.CharField(max_length=180, unique=True)
    ville = models.CharField(max_length=100, blank=True, default="")
    telephone_fictif = models.CharField(max_length=80, blank=True, default="")
    delai_livraison_jours = models.PositiveIntegerField(default=0)
    actif = models.BooleanField(default=True)

    def __str__(self):
        return self.nom

    class Meta:
        verbose_name_plural = "Fournisseurs"


class Produit(models.Model):
    reference = models.CharField(max_length=40, unique=True)
    designation = models.CharField(max_length=180)
    categorie = models.ForeignKey(Categorie, on_delete=models.PROTECT, related_name="produits")
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, related_name="produits")
    cout_unitaire = models.PositiveBigIntegerField()
    prix_vente = models.PositiveBigIntegerField()
    stock_minimum = models.PositiveIntegerField(default=0)
    actif = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.reference} - {self.designation}"

    class Meta:
        verbose_name_plural = "Produits"


class Achat(models.Model):
    numero = models.CharField(max_length=40, unique=True)
    fournisseur = models.ForeignKey(Fournisseur, on_delete=models.PROTECT, related_name="achats")
    agence = models.ForeignKey(Agence, on_delete=models.PROTECT, related_name="achats")
    date_achat = models.DateField(db_index=True)
    statut = models.CharField(max_length=40)
    total_ht = models.PositiveBigIntegerField()

    def __str__(self):
        return self.numero

    class Meta:
        verbose_name_plural = "Achats"


class Vente(models.Model):
    numero = models.CharField(max_length=40, unique=True)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="ventes")
    agence = models.ForeignKey(Agence, on_delete=models.PROTECT, related_name="ventes")
    date_vente = models.DateField(db_index=True)
    canal = models.CharField(max_length=60)
    statut = models.CharField(max_length=40)
    total_ht = models.PositiveBigIntegerField()
    cout_marchandises = models.PositiveBigIntegerField()

    def __str__(self):
        return self.numero

    class Meta:
        verbose_name_plural = "Ventes"


class LigneAchat(models.Model):
    achat = models.ForeignKey(Achat, on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey(Produit, on_delete=models.PROTECT)
    quantite = models.PositiveIntegerField()
    cout_unitaire = models.PositiveBigIntegerField()
    montant = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "Ligne d'achat"
        verbose_name_plural = "Lignes d'achat"
        constraints = [models.UniqueConstraint(fields=["achat", "produit"], name="senperf_unique_achat_produit")]


class LigneVente(models.Model):
    vente = models.ForeignKey(Vente, on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey(Produit, on_delete=models.PROTECT)
    quantite = models.PositiveIntegerField()
    prix_unitaire = models.PositiveBigIntegerField()
    cout_unitaire = models.PositiveBigIntegerField()
    montant = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "Ligne de vente"
        verbose_name_plural = "Lignes de vente"
        constraints = [models.UniqueConstraint(fields=["vente", "produit"], name="senperf_unique_vente_produit")]


class PaiementClient(models.Model):
    vente = models.ForeignKey(Vente, on_delete=models.PROTECT, related_name="paiements")
    date_paiement = models.DateField(db_index=True)
    moyen = models.CharField(max_length=60)
    montant = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "Paiement client"
        verbose_name_plural = "Paiements clients"


class PaiementFournisseur(models.Model):
    achat = models.ForeignKey(Achat, on_delete=models.PROTECT, related_name="paiements")
    date_paiement = models.DateField(db_index=True)
    moyen = models.CharField(max_length=60)
    montant = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "Paiement fournisseur"
        verbose_name_plural = "Paiements fournisseurs"


class MouvementStock(models.Model):
    date_mouvement = models.DateField(db_index=True)
    agence = models.ForeignKey(Agence, on_delete=models.PROTECT, related_name="mouvements_stock")
    produit = models.ForeignKey(Produit, on_delete=models.PROTECT, related_name="mouvements_stock")
    type_mouvement = models.CharField(max_length=60)
    quantite_signee = models.IntegerField()
    reference_document = models.CharField(max_length=80)
    commentaire = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = "Mouvement de stock"
        verbose_name_plural = "Mouvements de stock"
        indexes = [models.Index(fields=["agence", "produit"], name="senperf_stock_agence_idx")]


class RetourClient(models.Model):
    vente = models.ForeignKey(Vente, on_delete=models.PROTECT, related_name="retours")
    produit = models.ForeignKey(Produit, on_delete=models.PROTECT)
    date_retour = models.DateField(db_index=True)
    quantite = models.PositiveIntegerField()
    montant_rembourse = models.PositiveBigIntegerField()
    motif = models.CharField(max_length=250)
    reintegre_stock = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Retour client"
        verbose_name_plural = "Retours clients"


class Depense(models.Model):
    agence = models.ForeignKey(Agence, on_delete=models.PROTECT, related_name="depenses")
    date_depense = models.DateField(db_index=True)
    nature = models.CharField(max_length=100)
    libelle = models.CharField(max_length=200)
    montant = models.PositiveBigIntegerField()

    class Meta:
        verbose_name = "Dépense"
        verbose_name_plural = "Dépenses"


class Evenement(models.Model):
    date_debut = models.DateField(db_index=True)
    date_fin = models.DateField()
    nom = models.CharField(max_length=200)
    categorie = models.CharField(max_length=100)
    description = models.TextField()
    effet_ventes_pct = models.IntegerField()
    effet_couts_pct = models.IntegerField()
    hypothese = models.BooleanField(default=True)

    def __str__(self):
        return self.nom

    class Meta:
        verbose_name = "Événement"
        verbose_name_plural = "Événements"


class Alerte(models.Model):
    date_alerte = models.DateField(db_index=True)
    type_alerte = models.CharField(max_length=100)
    priorite = models.CharField(max_length=50)
    agence = models.ForeignKey(Agence, on_delete=models.SET_NULL, null=True, blank=True, related_name="alertes")
    produit = models.ForeignKey(Produit, on_delete=models.SET_NULL, null=True, blank=True, related_name="alertes")
    details = models.TextField()
    statut = models.CharField(max_length=50)

    class Meta:
        verbose_name = "Alerte"
        verbose_name_plural = "Alertes"
