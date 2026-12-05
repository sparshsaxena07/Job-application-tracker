import csv
import io
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Application, ApplicationStatusHistory
from .services import (
    change_application_status,
    create_application_with_history,
    update_application_with_history,
)


class ApplicationHTMLTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.alice = User.objects.create_user(username='alice', password='StrongPassword123!')
        self.bob = User.objects.create_user(username='bob', password='StrongPassword123!')

        self.alice_app = create_application_with_history(
            self.alice,
            {
                'company_name': 'Acme Corp',
                'role': 'Backend Intern',
                'location': 'Remote',
                'application_date': self.today - timedelta(days=5),
                'status': Application.APPLICATION_STATUS_APPLIED,
                'notes': 'Referred by alumni',
                'follow_up_date': self.today + timedelta(days=2),
                'follow_up_notes': 'Ping recruiter',
            },
        )
        self.bob_app = create_application_with_history(
            self.bob,
            {
                'company_name': 'Secret Co',
                'role': 'Platform Intern',
                'application_date': self.today - timedelta(days=3),
                'status': Application.APPLICATION_STATUS_INTERVIEW,
            },
        )

    def test_unauthenticated_access_redirects_to_login(self):
        for url in [
            reverse('dashboard'),
            reverse('create_application'),
            reverse('application_detail', args=[self.alice_app.pk]),
            reverse('edit_application', args=[self.alice_app.pk]),
            reverse('delete_application', args=[self.alice_app.pk]),
            reverse('import_applications'),
            reverse('export_applications'),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse('login'), resp.url)

    def test_dashboard_isolates_user_data_and_preserves_search_query(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse('dashboard'), {'q': 'Acme'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['query'], 'Acme')
        self.assertContains(response, 'value="Acme"')
        self.assertContains(response, 'Acme Corp')
        self.assertNotContains(response, 'Secret Co')

    def test_application_detail_displays_status_history(self):
        change_application_status(self.alice_app, Application.APPLICATION_STATUS_INTERVIEW)
        self.client.force_login(self.alice)
        response = self.client.get(reverse('application_detail', args=[self.alice_app.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['status_history']), 2)
        self.assertContains(response, 'Applied')
        self.assertContains(response, 'Interview')

    def test_dashboard_highlights_overdue_and_upcoming_followups(self):
        create_application_with_history(
            self.alice,
            {
                'company_name': 'PastDue Inc',
                'role': 'SWE Intern',
                'application_date': self.today - timedelta(days=10),
                'status': Application.APPLICATION_STATUS_APPLIED,
                'follow_up_date': self.today - timedelta(days=1),
            },
        )
        self.client.force_login(self.alice)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['upcoming_follow_ups_count'], 1)
        self.assertEqual(response.context['overdue_follow_ups_count'], 1)
        self.assertContains(response, 'Overdue')

    def test_create_application_and_initial_history(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('create_application'),
            {
                'company_name': 'Stripe',
                'role': 'Backend Engineer Intern',
                'location': 'Dublin',
                'application_date': self.today.isoformat(),
                'status': 'I',
                'notes': 'Online assessment done',
                'follow_up_date': (self.today + timedelta(days=4)).isoformat(),
                'follow_up_notes': 'Follow up on OA',
            },
        )
        self.assertRedirects(response, reverse('dashboard'))
        created = Application.objects.get(user=self.alice, company_name='Stripe')
        history = list(created.status_history.all())
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0].previous_status)
        self.assertEqual(history[0].new_status, 'I')

    def test_create_application_rejects_invalid_dates_and_blank_fields(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('create_application'),
            {
                'company_name': '   ',
                'role': 'Intern',
                'application_date': (self.today + timedelta(days=2)).isoformat(),
                'status': 'A',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Application.objects.filter(user=self.alice).count(), 1)

    def test_edit_application_invalid_post_preserves_errors_and_does_not_overwrite(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse('edit_application', args=[self.alice_app.pk]),
            {
                'company_name': '   ',
                'role': 'Updated Role',
                'application_date': self.today.isoformat(),
                'follow_up_date': (self.today - timedelta(days=1)).isoformat(),
                'status': 'I',
            },
        )
        self.assertEqual(response.status_code, 200)
        form = response.context['form']
        self.assertFalse(form.is_valid())
        self.assertIn('company_name', form.errors)
        self.assertIn('follow_up_date', form.errors)
        self.assertEqual(form.data['role'], 'Updated Role')
        self.alice_app.refresh_from_db()
        self.assertEqual(self.alice_app.company_name, 'Acme Corp')
        self.assertEqual(self.alice_app.status, 'A')

    def test_edit_application_valid_post_records_history_only_on_status_change(self):
        self.client.force_login(self.alice)
        resp1 = self.client.post(
            reverse('edit_application', args=[self.alice_app.pk]),
            {
                'company_name': 'Acme Corp Updated',
                'role': 'Backend Intern',
                'application_date': self.alice_app.application_date.isoformat(),
                'status': 'A',
            },
        )
        self.assertRedirects(resp1, reverse('dashboard'))
        self.assertEqual(self.alice_app.status_history.count(), 1)

        resp2 = self.client.post(
            reverse('edit_application', args=[self.alice_app.pk]),
            {
                'company_name': 'Acme Corp Updated',
                'role': 'Backend Intern',
                'application_date': self.alice_app.application_date.isoformat(),
                'status': 'I',
            },
        )
        self.assertRedirects(resp2, reverse('dashboard'))
        self.assertEqual(self.alice_app.status_history.count(), 2)
        latest = self.alice_app.status_history.first()
        self.assertEqual(latest.previous_status, 'A')
        self.assertEqual(latest.new_status, 'I')

    def test_other_user_cannot_view_edit_or_delete_application(self):
        self.client.force_login(self.alice)
        self.assertEqual(
            self.client.get(reverse('application_detail', args=[self.bob_app.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('edit_application', args=[self.bob_app.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('delete_application', args=[self.bob_app.pk])).status_code,
            404,
        )
        self.assertTrue(Application.objects.filter(pk=self.bob_app.pk).exists())

    def test_delete_application_removes_owned_record(self):
        self.client.force_login(self.alice)
        resp = self.client.post(reverse('delete_application', args=[self.alice_app.pk]))
        self.assertRedirects(resp, reverse('dashboard'))
        self.assertFalse(Application.objects.filter(pk=self.alice_app.pk).exists())

    def test_html_csv_export_and_import_ownership(self):
        self.client.force_login(self.alice)
        export_resp = self.client.get(reverse('export_applications'))
        self.assertEqual(export_resp.status_code, 200)
        self.assertEqual(export_resp['Content-Type'], 'text/csv')
        content = export_resp.content.decode('utf-8')
        self.assertIn('Acme Corp', content)
        self.assertNotIn('Secret Co', content)

        csv_body = (
            'company_name,role,application_date,status,notes\n'
            f'Cloudflare,Systems Intern,{self.today.isoformat()},Interview,Round 1\n'
            f',Missing Company,{self.today.isoformat()},Applied,Bad row\n'
        ).encode('utf-8')
        uploaded = SimpleUploadedFile('apps.csv', csv_body, content_type='text/csv')
        import_resp = self.client.post(reverse('import_applications'), {'file': uploaded})
        self.assertEqual(import_resp.status_code, 200)
        summary = import_resp.context['import_summary']
        self.assertEqual(summary['created_count'], 1)
        self.assertEqual(summary['failed_count'], 1)
        self.assertTrue(
            Application.objects.filter(user=self.alice, company_name='Cloudflare', status='I').exists()
        )


class ServiceTransactionTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_user(username='txuser', password='StrongPassword123!')
        self.app = create_application_with_history(
            self.user,
            {
                'company_name': 'TxCorp',
                'role': 'Backend Intern',
                'application_date': self.today,
                'status': 'A',
            },
        )

    def test_change_status_rolls_back_atomically_if_history_creation_fails(self):
        with patch.object(
            ApplicationStatusHistory.objects,
            'create',
            side_effect=RuntimeError('Simulated DB failure'),
        ):
            with self.assertRaises(RuntimeError):
                change_application_status(self.app, 'I')

        self.app.refresh_from_db()
        self.assertEqual(self.app.status, 'A')
        self.assertEqual(self.app.status_history.count(), 1)

    def test_update_application_rolls_back_atomically_if_history_creation_fails(self):
        with patch.object(
            ApplicationStatusHistory.objects,
            'create',
            side_effect=RuntimeError('Simulated DB failure'),
        ):
            with self.assertRaises(RuntimeError):
                update_application_with_history(
                    self.app,
                    {'company_name': 'MutatedName', 'status': 'O'},
                )

        self.app.refresh_from_db()
        self.assertEqual(self.app.company_name, 'TxCorp')
        self.assertEqual(self.app.status, 'A')
        self.assertEqual(self.app.status_history.count(), 1)


class ApplicationAPITests(APITestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.alice = User.objects.create_user(username='alice', password='StrongPassword123!')
        self.bob = User.objects.create_user(username='bob', password='StrongPassword123!')
        self.alice_token = Token.objects.create(user=self.alice)
        self.bob_token = Token.objects.create(user=self.bob)

        self.app1 = create_application_with_history(
            self.alice,
            {
                'company_name': 'Google',
                'role': 'SWE Intern',
                'location': 'NYC',
                'application_date': self.today - timedelta(days=5),
                'status': 'I',
                'follow_up_date': self.today + timedelta(days=3),
                'follow_up_notes': 'Ask about team matching',
            },
        )
        self.app2 = create_application_with_history(
            self.alice,
            {
                'company_name': 'Datadog',
                'role': 'Backend Intern',
                'application_date': self.today - timedelta(days=2),
                'status': 'O',
                'follow_up_date': self.today - timedelta(days=1),
                'follow_up_notes': 'Reply to offer deadline',
            },
        )
        self.bob_app = create_application_with_history(
            self.bob,
            {
                'company_name': 'BobCo',
                'role': 'Intern',
                'application_date': self.today - timedelta(days=1),
                'status': 'A',
            },
        )

    def _auth_as(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_unauthenticated_api_requests_are_rejected(self):
        self.client.credentials()
        self.assertEqual(self.client.get(reverse('api-application-list')).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(reverse('api-application-stats')).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get(reverse('api-application-follow-ups')).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_crud_and_user_isolation(self):
        self._auth_as(self.alice_token)

        # Create
        create_resp = self.client.post(
            reverse('api-application-list'),
            {
                'company_name': 'Linear',
                'role': 'Product Engineer Intern',
                'application_date': self.today.isoformat(),
                'status': 'A',
                'follow_up_date': (self.today + timedelta(days=7)).isoformat(),
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        created_id = create_resp.data['id']

        # Retrieve detail includes status_history and hides user sensitive info
        detail_resp = self.client.get(reverse('api-application-detail', args=[created_id]))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(detail_resp.data['status_history']), 1)
        self.assertNotIn('user', detail_resp.data)

        # Update
        patch_resp = self.client.patch(
            reverse('api-application-detail', args=[created_id]),
            {'role': 'Backend Engineer Intern', 'status': 'I'},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(ApplicationStatusHistory.objects.filter(application_id=created_id).count(), 2)

        # Bob cannot access or modify Alice's record
        self._auth_as(self.bob_token)
        self.assertEqual(
            self.client.get(reverse('api-application-detail', args=[created_id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(
                reverse('api-application-update-status', args=[created_id]),
                {'status': 'R'},
                format='json',
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(reverse('api-application-detail', args=[created_id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Alice deletes her record
        self._auth_as(self.alice_token)
        del_resp = self.client.delete(reverse('api-application-detail', args=[created_id]))
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Application.objects.filter(pk=created_id).exists())

    def test_api_status_update_and_duplicate_prevention(self):
        self._auth_as(self.alice_token)
        url = reverse('api-application-update-status', args=[self.app1.pk])

        # Same status -> no duplicate history entry
        same_resp = self.client.patch(url, {'status': 'I'}, format='json')
        self.assertEqual(same_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(same_resp.data['status_changed'])
        self.assertEqual(self.app1.status_history.count(), 1)

        # New status -> records transition
        change_resp = self.client.patch(url, {'status': 'O'}, format='json')
        self.assertEqual(change_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(change_resp.data['status_changed'])
        self.assertEqual(self.app1.status_history.count(), 2)

        # History endpoint returns entries in reverse chronological order
        hist_resp = self.client.get(reverse('api-application-history', args=[self.app1.pk]))
        self.assertEqual(hist_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(hist_resp.data['count'], 2)
        self.assertEqual(hist_resp.data['results'][0]['previous_status'], 'I')
        self.assertEqual(hist_resp.data['results'][0]['new_status'], 'O')

    def test_api_filtering_searching_ordering_and_pagination(self):
        for idx in range(12):
            create_application_with_history(
                self.alice,
                {
                    'company_name': f'BatchCo {idx}',
                    'role': 'Data Intern',
                    'application_date': self.today - timedelta(days=idx),
                    'status': 'A',
                },
            )
        self._auth_as(self.alice_token)

        # Pagination
        page1 = self.client.get(reverse('api-application-list'), {'page_size': 5})
        self.assertEqual(page1.status_code, status.HTTP_200_OK)
        self.assertEqual(page1.data['count'], 14)
        self.assertEqual(len(page1.data['results']), 5)
        self.assertIsNotNone(page1.data['next'])

        # Status filter + invalid status error
        filtered = self.client.get(reverse('api-application-list'), {'status': 'O'})
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(filtered.data['count'], 1)
        self.assertEqual(filtered.data['results'][0]['company_name'], 'Datadog')

        bad_filter = self.client.get(reverse('api-application-list'), {'status': 'INVALID'})
        self.assertEqual(bad_filter.status_code, status.HTTP_400_BAD_REQUEST)

        # Search
        searched = self.client.get(reverse('api-application-list'), {'search': 'Google'})
        self.assertEqual(searched.status_code, status.HTTP_200_OK)
        self.assertEqual(searched.data['count'], 1)

        # Ordering by application_date ascending
        ordered = self.client.get(
            reverse('api-application-list'),
            {'ordering': 'application_date', 'page_size': 20},
        )
        dates = [item['application_date'] for item in ordered.data['results']]
        self.assertEqual(dates, sorted(dates))

    def test_api_stats_and_query_efficiency(self):
        self._auth_as(self.alice_token)
        # 1 token auth lookup + 1 status aggregation + 1 follow-up aggregate = 3 queries
        with self.assertNumQueries(3):
            resp = self.client.get(reverse('api-application-stats'))

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['total_count'], 2)
        self.assertEqual(resp.data['status_counts'], {'A': 0, 'I': 1, 'R': 0, 'O': 1})
        self.assertEqual(resp.data['interview_rate'], 50.0)
        self.assertEqual(resp.data['offer_rate'], 50.0)
        self.assertEqual(resp.data['upcoming_follow_ups_count'], 1)
        self.assertEqual(resp.data['overdue_follow_ups_count'], 1)

    def test_api_follow_ups_endpoint_scopes(self):
        self._auth_as(self.alice_token)
        url = reverse('api-application-follow-ups')

        upcoming = self.client.get(url)
        self.assertEqual(upcoming.status_code, status.HTTP_200_OK)
        self.assertEqual(upcoming.data['count'], 1)
        self.assertEqual(upcoming.data['results'][0]['company_name'], 'Google')
        self.assertFalse(upcoming.data['results'][0]['is_follow_up_overdue'])

        overdue = self.client.get(url, {'scope': 'overdue'})
        self.assertEqual(overdue.status_code, status.HTTP_200_OK)
        self.assertEqual(overdue.data['count'], 1)
        self.assertEqual(overdue.data['results'][0]['company_name'], 'Datadog')
        self.assertTrue(overdue.data['results'][0]['is_follow_up_overdue'])

        all_scope = self.client.get(url, {'scope': 'all'})
        self.assertEqual(all_scope.status_code, status.HTTP_200_OK)
        self.assertEqual(all_scope.data['count'], 2)

        invalid_scope = self.client.get(url, {'scope': 'unknown'})
        self.assertEqual(invalid_scope.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_csv_import_validation_and_export_ownership(self):
        self._auth_as(self.alice_token)

        # Partial success import
        csv_data = (
            'company_name,role,location,application_date,status,follow_up_date,notes\n'
            f'Figma,Product Intern,SF,{self.today.isoformat()},Applied,{(self.today + timedelta(days=5)).isoformat()},Great team\n'
            f'BadDate,Intern,SF,12/31/2025,Applied,,Invalid date\n'
            f'BadStatus,Intern,SF,{self.today.isoformat()},UnknownStatus,,Invalid status\n'
            f'BadFollowUp,Intern,SF,{self.today.isoformat()},Applied,{(self.today - timedelta(days=2)).isoformat()},Invalid follow-up\n'
        ).encode('utf-8')
        file_obj = SimpleUploadedFile('import.csv', csv_data, content_type='text/csv')
        import_resp = self.client.post(
            reverse('api-application-import-csv'),
            {'file': file_obj},
            format='multipart',
        )
        self.assertEqual(import_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(import_resp.data['total_rows'], 4)
        self.assertEqual(import_resp.data['created_count'], 1)
        self.assertEqual(import_resp.data['failed_count'], 3)
        self.assertEqual(len(import_resp.data['errors']), 3)
        self.assertTrue(Application.objects.filter(user=self.alice, company_name='Figma').exists())
        self.assertFalse(Application.objects.filter(company_name='BadDate').exists())

        # Missing required headers fails cleanly with 400
        bad_headers = SimpleUploadedFile(
            'bad.csv',
            b'company_name,location\nOnlyName,NYC\n',
            content_type='text/csv',
        )
        bad_resp = self.client.post(
            reverse('api-application-import-csv'),
            {'file': bad_headers},
            format='multipart',
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Export returns only Alice's records
        export_resp = self.client.get(reverse('api-application-export-csv'))
        self.assertEqual(export_resp.status_code, status.HTTP_200_OK)
        rows = list(csv.DictReader(io.StringIO(export_resp.content.decode('utf-8'))))
        companies = {r['company_name'] for r in rows}
        self.assertEqual(companies, {'Google', 'Datadog', 'Figma'})
        self.assertNotIn('BobCo', companies)

    def test_api_rejects_future_application_date_and_early_followup(self):
        self._auth_as(self.alice_token)
        resp = self.client.post(
            reverse('api-application-list'),
            {
                'company_name': 'FutureCorp',
                'role': 'Intern',
                'application_date': (self.today + timedelta(days=3)).isoformat(),
                'follow_up_date': self.today.isoformat(),
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('application_date', resp.data)
