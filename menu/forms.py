from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Dish, Event, Guest, GuestPreference, Ingredient


class BootstrapFields:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if not widget.is_hidden:
                widget.attrs['class'] = (
                    'form-select' if isinstance(widget, forms.Select) else 'form-control'
                )


class SignInForm(BootstrapFields, AuthenticationForm):
    pass


class RegistrationForm(BootstrapFields, UserCreationForm):
    pass


class EventForm(BootstrapFields, forms.ModelForm):
    class Meta:
        model = Event
        fields = ['name', 'date', 'guest_count']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}


class GuestCountForm(BootstrapFields, forms.ModelForm):
    class Meta:
        model = Event
        fields = ['guest_count']

    def clean_guest_count(self):
        count = self.cleaned_data['guest_count']
        if count and count < self.instance.guests.count():
            raise forms.ValidationError('Количество гостей меньше числа добавленных имён.')
        return count


class FavoritesForm(forms.ModelForm):
    class Meta:
        model = Guest
        fields = ['favorite_dishes']
        widgets = {'favorite_dishes': forms.CheckboxSelectMultiple()}


class GuestForm(BootstrapFields, forms.ModelForm):
    class Meta:
        model = Guest
        fields = ['name']


class EventMenuForm(forms.Form):
    dishes = forms.ModelMultipleChoiceField(
        label='Блюда', queryset=Dish.objects.none(), required=False
    )

    def __init__(self, *args, category, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['dishes'].queryset = Dish.objects.filter(category=category)


class GuestPreferenceForm(BootstrapFields, forms.Form):
    ingredient = forms.ModelChoiceField(label='Ингредиент', queryset=Ingredient.objects.all())
    kind = forms.ChoiceField(
        label='Предпочтение', choices=[('', 'Выберите предпочтение'), *GuestPreference.Kind.choices]
    )


class RecipeSearchForm(BootstrapFields, forms.Form):
    title = forms.CharField(label='Название рецепта', max_length=55, initial='Сырники')


class RecipeReviewForm(BootstrapFields, forms.Form):
    variant = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    source_title = forms.CharField(max_length=150, widget=forms.HiddenInput)
    name = forms.CharField(label='Блюдо', max_length=150)
    category = forms.ChoiceField(label='Категория', choices=Dish.Category.choices)
    servings = forms.IntegerField(label='Количество порций', min_value=1)
    ingredients = forms.CharField(label='Состав на весь рецепт', widget=forms.Textarea)
    instructions = forms.CharField(label='Приготовление', widget=forms.Textarea)
