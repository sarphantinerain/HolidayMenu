from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse


class AccountTests(TestCase):
    password = 'Example-passphrase-348!'

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='host', password=self.password
        )

    def test_registration_creates_an_ordinary_user(self):
        response = self.client.post(
            reverse('menu:register'),
            {
                'username': 'new-host',
                'password1': self.password,
                'password2': self.password,
                'is_staff': 'true',
                'is_superuser': 'true',
            },
        )

        self.assertRedirects(response, reverse('menu:login'))
        user = get_user_model().objects.get(username='new-host')
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_with_mismatched_passwords_displays_errors(self):
        response = self.client.post(
            reverse('menu:register'),
            {
                'username': 'new-host',
                'password1': self.password,
                'password2': 'a-different-password!',
            },
        )

        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(get_user_model().objects.filter(username='new-host').exists())

    def test_dashboard_redirects_guest_and_opens_after_login(self):
        dashboard_url = reverse('menu:dashboard')
        login_url = reverse('menu:login')
        response = self.client.get(dashboard_url)
        self.assertRedirects(response, f'{login_url}?next={dashboard_url}')

        response = self.client.post(
            login_url,
            {'username': self.user.username, 'password': self.password, 'next': dashboard_url},
            follow=True,
        )
        self.assertRedirects(response, dashboard_url)
        self.assertContains(response, self.user.username)

    def test_incorrect_password_does_not_log_in(self):
        response = self.client.post(
            reverse('menu:login'),
            {'username': self.user.username, 'password': 'wrong-password'},
        )

        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_redirect_stays_on_site(self):
        response = self.client.post(
            reverse('menu:login'),
            {
                'username': self.user.username,
                'password': self.password,
                'next': 'https://example.com/',
            },
        )

        self.assertRedirects(response, reverse('menu:dashboard'))

    def test_logout_requires_post_and_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        logout_url = reverse('menu:logout')

        self.assertEqual(client.get(logout_url).status_code, 405)
        self.assertEqual(client.post(logout_url).status_code, 403)
        self.assertIn('_auth_user_id', client.session)

        client.get(reverse('menu:dashboard'))
        response = client.post(
            logout_url, {'csrfmiddlewaretoken': client.cookies['csrftoken'].value}
        )
        self.assertRedirects(response, reverse('menu:home'))
        self.assertNotIn('_auth_user_id', client.session)

    def test_admin_requires_staff_account(self):
        admin_url = reverse('admin:index')
        self.client.force_login(self.user)
        self.assertRedirects(
            self.client.get(admin_url), f"{reverse('admin:login')}?next={admin_url}"
        )

        administrator = get_user_model().objects.create_superuser(
            username='administrator', password=self.password
        )
        self.client.force_login(administrator)
        self.assertEqual(self.client.get(admin_url).status_code, 200)
