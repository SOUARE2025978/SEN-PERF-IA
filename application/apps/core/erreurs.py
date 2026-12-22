"""Pages d'erreur intégrées à l'interface (403, 404, 500)."""
from django.shortcuts import render


def erreur_403(request, exception=None):
    return render(request, '403.html', {'message': 'Votre rôle ne permet pas d’ouvrir cette page ou d’effectuer cette action.'}, status=403)


def erreur_404(request, exception=None):
    return render(request, '404.html', status=404)


def erreur_500(request):
    return render(request, '500.html', status=500)
