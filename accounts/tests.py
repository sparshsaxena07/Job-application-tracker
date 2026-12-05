from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase


class AccountsHTMLAuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='alice',
            password='StrongPassword123!',
        )

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'newuser',
                'password1': 'StrongPassword123!',
                'password2': 'StrongPassword123!',
            },
        )
        self.assertRedirects(response, reverse('dashboard'))
        self.assertTrue(User.objects.filter(username='newuser').exists())
        self.assertTrue(int(self.client.session['_auth_user_id']) > 0)

    def test_signup_invalid_passwords_shows_errors(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'baduser',
                'password1': 'StrongPassword123!',
                'password2': 'DifferentPassword123!',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='baduser').exists())
        self.assertFormError(response.context['form'], 'password2', "The two password fields didn’t match.")

    def test_login_and_logout_flow(self):
        login_resp = self.client.post(
            reverse('login'),
            {'username': 'alice', 'password': 'StrongPassword123!'},
        )
        self.assertRedirects(login_resp, reverse('dashboard'))

        logout_resp = self.client.post(reverse('logout'))
        self.assertRedirects(logout_resp, reverse('login'))

        dashboard_resp = self.client.get(reverse('dashboard'))
        self.assertRedirects(dashboard_resp, f"{reverse('login')}?next={reverse('dashboard')}")

    def test_authenticated_user_redirected_from_signup_and_login(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse('signup')), reverse('dashboard'))
        self.assertRedirects(self.client.get(reverse('login')), reverse('dashboard'))


class AccountsAPIAuthTests(APITestCase):
    def test_api_register_returns_token_and_hides_password(self):
        response = self.client.post(
            reverse('api-register'),
            {
                'username': 'apiuser',
                'email': 'api@example.com',
                'password': 'StrongPassword123!',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('token', response.data)
        self.assertEqual(response.data['user']['username'], 'apiuser')
        self.assertNotIn('password', response.data['user'])
        self.assertTrue(Token.objects.filter(user__username='apiuser').exists())

    def test_api_register_rejects_weak_password(self):
        response = self.client.post(
            reverse('api-register'),
            {'username': 'weakuser', 'password': '123'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', response.data)

    def test_api_token_login_success_and_failure(self):
        User.objects.create_user(username='bob', password='StrongPassword123!')

        ok_resp = self.client.post(
            reverse('api-token'),
            {'username': 'bob', 'password': 'StrongPassword123!'},
            format='json',
        )
        self.assertEqual(ok_resp.status_code, status.HTTP_200_OK)
        self.assertIn('token', ok_resp.data)

        bad_resp = self.client.post(
            reverse('api-token'),
            {'username': 'bob', 'password': 'wrong'},
            format='json',
        )
        self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)
