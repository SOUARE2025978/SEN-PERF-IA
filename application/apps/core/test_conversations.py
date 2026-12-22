import json
import re
import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase,Client,override_settings
from django.urls import reverse

from .models import Membership, Company, Conversation, ChatTurn
from .secours import code_personnel


class DiscussionTests(TestCase):
    def setUp(self):
        self.co=Company.objects.create(name='Atelier privé')
        self.u=User.objects.create_user('lecteur')
        self.member=Membership.objects.create(company=self.co,user=self.u,role='admin')
        self.client.force_login(self.u)
        self.index=reverse('chat_history')
        self.endpoint=reverse('assistant_inline')

    def ask(self,text='Mon chiffre d’affaires ?',**args):
        return self.client.post(self.endpoint,dict(question=text,**args))

    def test_new_and_reopen(self):
        first=self.ask().json()['thread']
        self.ask('Mes stocks ?')
        self.client.logout()
        self.client.force_login(self.u)
        self.assertEqual(len(self.client.get(self.index).json()['threads']),2)
        detail=self.client.get(self.index+str(first['id'])+'/').json()
        self.assertEqual(detail['messages'][0]['text'],'Mon chiffre d’affaires ?')
        self.assertEqual(len(detail['messages']),2)

    def test_privacy(self):
        pk=self.ask().json()['thread']['id']
        url=self.index+str(pk)+'/'
        u=User.objects.create_user('autre')
        Membership.objects.create(user=u,company=self.co,role='admin')
        self.client.force_login(u)
        self.assertFalse(self.client.get(self.index).json()['threads'])
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(url,{'action':'delete'}).status_code,404)
        self.assertEqual(self.ask(thread=pk).status_code,404)
        self.client.force_login(self.u)
        other=Company.objects.create(name='Autre société')
        Membership.objects.create(user=self.u,company=other,role='admin')
        session=self.client.session
        session['active_company_id']=other.pk
        session.save()
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(self.index,HTTP_X_SENPERF_OWNER=f'{self.u.pk}:{self.co.pk}').status_code,404)

    def test_role_change(self):
        pk=self.ask('Quelle est ma marge ?').json()['thread']['id']
        self.member.role='employee'
        self.member.save()
        self.assertEqual(self.client.get(self.index+str(pk)+'/').status_code,404)
        self.assertFalse(self.client.get(self.index).json()['threads'])

    def test_rename_search_delete(self):
        pk=self.ask().json()['thread']['id']
        url=self.index+str(pk)+'/'
        self.assertEqual(self.client.post(url,{'action':'rename','title':'  Suivi  '}).json()['thread']['title'],'Suivi')
        self.assertTrue(self.client.get(self.index,{'q':'Suivi'}).json()['threads'])
        self.assertTrue(self.client.get(self.index,{'q':'chiffre'}).json()['threads'])
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertTrue(self.client.post(url,{'action':'delete'}).json()['deleted'])
        self.assertFalse(ChatTurn.objects.exists())

    def test_retry(self):
        rid=uuid.uuid4().hex
        first=self.ask(request_id=rid).json()
        self.assertEqual(self.ask(request_id=rid).json()['thread'],first['thread'])
        self.assertEqual(ChatTurn.objects.count(),1)
        self.assertEqual(self.ask('Question différente',request_id=rid).status_code,409)

    def test_context_from_server(self):
        pk=self.ask().json()['thread']['id']
        with patch('apps.core.chat.answer_question',return_value={'answer':'analyse'}) as engine:
            self.ask('Et hier ?',thread=pk,historique='[{"role":"user","text":"donnée falsifiée"}]')
            history=engine.call_args.kwargs['history']
            self.assertEqual(history[0]['text'],'Mon chiffre d’affaires ?')
        self.assertEqual(Conversation.objects.count(),1)
        self.assertEqual(ChatTurn.objects.count(),2)

    def test_migration(self):
        old=[dict(role='user',text='Ancien message'),dict(role='assistant',text='Réponse locale')]
        r=self.client.post(self.index,{'action':'restore','messages':json.dumps(old)})
        self.assertEqual(r.json()['messages'][1]['text'],'Réponse locale')
        self.assertEqual(self.client.post(self.index,{'action':'restore','messages':'[{}]'}).status_code,400)

    def test_csrf(self):
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.u)
        self.assertEqual(client.post(self.endpoint,{'question':'Mon CA'}).status_code,403)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class BienvenueTests(TestCase):
    def setUp(self):
        self.client.post(reverse('register'),dict(first_name='Awa',last_name='Test',email='Awa@exemple.sn',
            password1='Pilotage-Reel!2026',password2='Pilotage-Reel!2026'))
        self.client.post(reverse('choisir_identifiant'),{'identifiant':'awa.choix'})
        self.user=User.objects.get(email='awa@exemple.sn')
        self.message=mail.outbox[0]
        self.link=re.search(r'http://testserver/inscription/continuer/\S+',self.message.body).group(0)

    def test_code_et_identifiant(self):
        self.assertEqual(self.message.to,['awa@exemple.sn'])
        for body in (self.message.body,self.message.alternatives[0][0]):
            self.assertIn('awa.choix',body)
            self.assertNotIn(code_personnel(self.user),body)
            self.assertIn('Sécurité et accès',body)
            self.assertNotIn('Pilotage-Reel!',body)

    def test_lien_une_fois(self):
        self.assertRedirects(self.client.get(self.link),reverse('company_setup'),fetch_redirect_response=False)
        self.client.logout()
        self.assertRedirects(self.client.get(self.link),reverse('login'),fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id',self.client.session)

    def test_code_avec_smtp(self):
        code=code_personnel(self.user)
        url=reverse('password_reset')
        self.assertContains(self.client.get(url),'Code de secours')
        data={'email':'awa.choix','code':code}
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertContains(self.client.post(url,data),'Vérifiez votre identifiant')
        self.client.post(reverse('renvoyer_confirmation'),{'email':self.user.email})
        self.assertNotIn(code,mail.outbox[-1].body)

    def test_changement_invalide(self):
        secret=code_personnel(self.user)
        self.user.set_password('Mot-De-Passe!2027')
        self.user.save()
        self.assertNotEqual(secret,code_personnel(self.user))
        self.assertRedirects(self.client.get(self.link),reverse('login'),fetch_redirect_response=False)
