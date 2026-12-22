"""Sign-in, first-run account setup and sign-out for OCSF Neon."""
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import security


def _no_accounts():
    return not get_user_model().objects.exists()


class NeonLoginView(LoginView):
    template_name = 'neon/auth.html'
    redirect_authenticated_user = True
    extra_context = {'mode': 'login', 'title': 'Sign in'}

    def dispatch(self, request, *args, **kwargs):
        if _no_accounts():
            return redirect('neon:setup')
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        username = request.POST.get('username', '')
        if security.locked_out(request, username):
            form = self.form_class(request)   # unbound: the password is never even checked
            minutes = settings.LOGIN_LOCKOUT_SECONDS // 60
            return self.render_to_response(self.get_context_data(
                form=form, lockout=f'Too many wrong attempts. Sign-in is locked for up to {minutes} minutes.'),
                status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        security.record_failure(self.request, self.request.POST.get('username', ''))
        return super().form_invalid(form)

    def form_valid(self, form):
        security.clear_failures(self.request, form.get_user().get_username())
        return super().form_valid(form)


class SetupForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username',)


@login_not_required
@sensitive_post_parameters('password1', 'password2')
@csrf_protect
@never_cache
@require_http_methods(['GET', 'POST'])
def setup(request):
    """Create the very first account. Only works while there are no accounts, and only from
    the computer running the app, so nobody on the network can claim it first."""
    if not _no_accounts():
        return redirect('neon:login')
    if not security.is_local(request):
        return render(request, 'neon/auth.html', {'mode': 'remote', 'title': 'Setup needed'}, status=403)
    form = SetupForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save(commit=False)
        user.is_staff = user.is_superuser = True   # the owner can also use Admin
        user.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return redirect('/')
    return render(request, 'neon/auth.html', {'mode': 'setup', 'title': 'Create your account', 'form': form})


login_view = login_not_required(NeonLoginView.as_view())
