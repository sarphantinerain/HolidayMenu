from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods


@require_http_methods(['GET', 'HEAD', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('menu:dashboard')

    form = UserCreationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Аккаунт создан. Войдите с вашим именем пользователя и паролем.')
        return redirect('menu:login')

    return render(request, 'menu/register.html', {'form': form})


@login_required
def dashboard(request):
    return render(request, 'menu/dashboard.html')
