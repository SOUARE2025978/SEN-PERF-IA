# -*- coding: utf-8 -*-
"""Importe les donnees fournies dans la VRAIE base configuree par Django.

Aucune table externe n'est conservee comme source d'affichage apres l'import.
Les 17 tables de l'application Django utilisent les modeles ORM et sont
accessibles depuis l'admin Django / l'ORM / les vues du projet.
"""
import sqlite3
from pathlib import Path
from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

TABLES = [
    ("entreprise", "Entreprise"),
    ("agence", "Agence"),
    ("categorie", "Categorie"),
    ("client", "Client"),
    ("fournisseur", "Fournisseur"),
    ("produit", "Produit"),
    ("achat", "Achat"),
    ("vente", "Vente"),
    ("ligne_achat", "LigneAchat"),
    ("ligne_vente", "LigneVente"),
    ("paiement_client", "PaiementClient"),
    ("paiement_fournisseur", "PaiementFournisseur"),
    ("mouvement_stock", "MouvementStock"),
    ("retour_client", "RetourClient"),
    ("depense", "Depense"),
    ("evenement", "Evenement"),
    ("alerte", "Alerte"),
]


class Command(BaseCommand):
    help = "Charge les 17 tables du fichier fourni dans les modeles Django SEN-PERF AI."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source", type=str,
            required=True,
            help="Chemin de la source SQLite à importer",
        )

    def handle(self, *args, **options):
        source = Path(options["source"]).expanduser().resolve()
        if not source.is_file():
            raise CommandError(f"Fichier source absent : {source}")
        try:
            connexion = sqlite3.connect(str(source))
            connexion.row_factory = sqlite3.Row
            connexion.execute("PRAGMA query_only=ON")
            if connexion.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise CommandError("La source SQLite a échoué au contrôle d'intégrité.")
            donnees_tables = {}
            comptes_source = {}
            for nom, classe in TABLES:
                compte = connexion.execute(f"SELECT COUNT(*) FROM {nom}").fetchone()[0]
                comptes_source[nom] = compte
                donnees_tables[nom] = apps.get_model("senperf_metier", classe)
            existants = {nom: modele.objects.count() for nom, modele in donnees_tables.items()}
            if all(existants[nom] == comptes_source[nom] for nom in comptes_source):
                self.stdout.write(self.style.SUCCESS(
                    "Les données Django sont déjà importées (17 tables, mêmes effectifs)."
                ))
                return
            if any(existants.values()):
                raise CommandError(
                    "Certaines tables métier Django contiennent déjà des données. "
                    "Import annulé pour éviter toute modification ou duplication."
                )
            with transaction.atomic():
                for nom, _ in TABLES:
                    modele = donnees_tables[nom]
                    colonnes = [col[1] for col in connexion.execute(f"PRAGMA table_info({nom})")]
                    champs_modeles = {champ.attname for champ in modele._meta.concrete_fields}
                    if set(colonnes) != champs_modeles:
                        raise CommandError(
                            f"Champs incohérents dans {nom} : source={set(colonnes)} / "
                            f"Django={champs_modeles}"
                        )
                    curseur = connexion.execute(f"SELECT * FROM {nom} ORDER BY id")
                    while True:
                        paquet = curseur.fetchmany(500)
                        if not paquet:
                            break
                        objets = [modele(**dict(ligne)) for ligne in paquet]
                        modele.objects.bulk_create(objets, batch_size=500)
                    compte_charge = modele.objects.count()
                    if compte_charge != comptes_source[nom]:
                        raise CommandError(f"Contrôle incomplet pour {nom}.")
                    self.stdout.write(f"  {nom:24} : {compte_charge:>6} enregistrements")
            self.stdout.write(self.style.SUCCESS(
                "Import terminé dans la base Django. Les 17 modèles sont maintenant utilisables."
            ))
        except sqlite3.DatabaseError as erreur:
            raise CommandError(f"Source SQLite invalide : {erreur}") from erreur
        finally:
            if "connexion" in locals():
                connexion.close()
