"""Historique privé. Un tour complet est enregistré en une seule transaction."""
import json
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import Conversation, ChatTurn
from .utils import company_required
from services.analytics import agent
from services.analytics.assistant_engine import answer_question


def owned(request):
    expected=f'{request.user.pk}:{request.company.pk}'
    if request.headers.get('X-Senperf-Owner',expected)!=expected:
        raise Http404
    rows=Conversation.objects.filter(company=request.company,user=request.user)
    if request.membership.role=='employee':
        rows=rows.filter(restricted=False)
    return rows


def info(row):
    return dict(id=row.pk,title=row.title,updated=row.updated_at.isoformat())


def messages(turn):
    ts=int(turn.sent_at.timestamp()*1000)
    return [dict(role='user',text=turn.question,ts=ts),
            dict(role='assistant',turn_id=turn.pk,text=turn.answer,source=turn.source,ts=ts,days=turn.days,agent=turn.agent)]


def read(row):
    history=list(row.legacy)
    for turn in row.turns.order_by('pk').iterator():
        history.extend(messages(turn))
    return JsonResponse(dict(thread=info(row),messages=history))


@never_cache
@login_required
@company_required
@require_http_methods(['GET','POST'])
def history(request,pk=None):
    rows=owned(request)
    if request.method=='GET':
        if pk is not None:
            return read(get_object_or_404(rows,pk=pk))
        q=request.GET.get('q','').strip()[:100]
        if q:
            rows=rows.filter(Q(title__icontains=q)|Q(turns__question__icontains=q)|
                             Q(turns__answer__icontains=q)|Q(legacy__icontains=q)).distinct()
        return JsonResponse({'threads':[info(r) for r in rows.only('title','updated_at').order_by('-updated_at','-pk')]})
    action=request.POST.get('action')
    if action=='restore' and pk is None:
        # L’ancienne copie locale n’est jamais utilisée comme historique fiable du modèle.
        try:
            raw=json.loads(request.POST.get('messages',''))
            if not isinstance(raw,list) or not 1<=len(raw)<=60:
                raise ValueError
            items=[]
            for m in raw:
                if not isinstance(m,dict) or m.get('role') not in ('user','assistant') or not isinstance(m.get('text'),str) or len(m['text'])>20000:
                    raise ValueError
                ts=m.get('ts')
                items.append(dict(role=m['role'],text=m['text'],source='Import du navigateur · '+str(m.get('source',''))[:500],
                                  ts=ts if isinstance(ts,int) and 0<ts<10**13 else None))
        except (ValueError,TypeError):
            return JsonResponse({'message':'Historique local illisible.'},status=400)
        row=Conversation.objects.create(user=request.user,company=request.company,
            restricted=request.membership.role!='employee',title='Discussion importée du navigateur',legacy=items)
        return read(row)
    row=get_object_or_404(rows,pk=pk)
    if action=='delete':
        row.delete()
        return JsonResponse({'deleted':True})
    title=' '.join(request.POST.get('title','').split())
    if action=='rename' and 0<len(title)<=100:
        row.title=title
        row.save(update_fields=['title'])
        return JsonResponse({'thread':info(row)})
    return JsonResponse({'message':'Vérifiez le titre de la discussion.'},status=400)


def respond(request):
    rows=owned(request)
    if request.POST.get('enrich'):
        from services.analytics.local_copilot import complete_guide
        import ollama_bridge
        key=request.POST['enrich']
        if not key.isascii() or not key.isdigit() or len(key)>18:raise Http404
        turn=get_object_or_404(ChatTurn,pk=int(key),conversation__in=rows)
        if turn.agent.get('pending_guide'):
            model=ollama_bridge.status()['model']
            if model:
                result=complete_guide(dict(agent=turn.agent.copy(),answer=turn.answer,source=turn.source,mode=turn.mode),turn.question,model)
                ChatTurn.objects.filter(pk=turn.pk,conversation__in=rows,agent__pending_guide=True).update(**result)
                turn=get_object_or_404(ChatTurn,pk=turn.pk,conversation__in=rows)
        return JsonResponse({'message_data':messages(turn)[-1]})
    question=request.POST.get('question','').strip()
    if not question or len(question)>500:
        return JsonResponse({'message':'Saisissez une question de 1 à 500 caractères.'},status=400)
    try:
        rid=UUID(request.POST['request_id']) if request.POST.get('request_id') else None
        pk=int(request.POST.get('thread') or 0)
        if not 0<=pk<2**63:
            raise ValueError
    except ValueError:
        return JsonResponse({'message':'Discussion invalide.'},status=400)

    def previous():
        turn=ChatTurn.objects.select_related('conversation').filter(request_id=rid,conversation__in=rows).first()
        if turn and turn.question==question and (not pk or pk==turn.conversation_id):
            return JsonResponse(dict(answer=turn.answer,source=turn.source,mode=turn.mode,
                period_days=turn.days,agent=turn.agent,thread=info(turn.conversation),messages=messages(turn)))
        return JsonResponse({'message':'Actualisez la discussion.'},status=409)

    if rid and ChatTurn.objects.filter(request_id=rid).exists():
        return previous()
    context=[]
    if pk:
        row=get_object_or_404(rows,pk=pk)
        for turn in reversed(list(row.turns.order_by('-pk')[:3])):
            context.extend(messages(turn))
    from services.analytics.local_copilot import respond as assist
    result=assist(request.company,question,request.period_end,request.membership.role,request.period_days,context,facts=answer_question,defer=request.POST.get("progressive")=="1")
    try:
        with transaction.atomic():
            if pk:
                row=get_object_or_404(rows.select_for_update(),pk=pk)
            else:
                row=Conversation(user=request.user,company=request.company,title=' '.join(question.split())[:100])
            row.restricted=row.restricted or request.membership.role!='employee'
            row.save()
            turn=row.turns.create(question=question,answer=result['answer'],source=result.get('source',''),
                                  mode=result.get('mode',''),agent=result.get('agent',{}),days=result.get('period_days'),request_id=rid)
    except IntegrityError:
        if rid and ChatTurn.objects.filter(request_id=rid).exists():
            return previous()
        raise
    return JsonResponse(dict(result,thread=info(row),messages=messages(turn)))
