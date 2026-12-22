# -*- coding: utf-8 -*-
from django.contrib import admin
from django.apps import apps


# Chaque table metier est accessible depuis l'administration Django.
for modele in apps.get_app_config("senperf_metier").get_models():
    colonnes = [champ.name for champ in modele._meta.fields
                if not champ.is_relation and champ.name != "id"][:3]
    attributs = {
        "list_display": ("id", *colonnes),
        "list_per_page": 30,
        "ordering": ("-id",),
        "show_full_result_count": False,
    }
    admin.site.register(modele, type(f"Admin{modele.__name__}", (admin.ModelAdmin,), attributs))
