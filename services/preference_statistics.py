from dataclasses import dataclass
from io import BytesIO
from threading import Lock

from django.db.models import Count
from pandas import DataFrame

from menu.models import Dish, Event, GuestPreference


CHART_INGREDIENT_LIMIT = 10
_chart_lock = Lock()


@dataclass(frozen=True)
class IngredientPreferenceCounts:
    ingredient: str
    likes: int
    dislikes: int
    excludes: int


@dataclass(frozen=True)
class PreferenceReport:
    ingredients: list[IngredientPreferenceCounts]
    guests_with_preferences: int


def analyze_preferences(event: Event) -> PreferenceReport:
    preferences = GuestPreference.objects.filter(guest__event=event).values_list(
        'guest_id', 'ingredient__name', 'kind'
    ).order_by()
    frame = DataFrame.from_records(preferences, columns=['guest_id', 'ingredient', 'kind'])
    if frame.empty:
        return PreferenceReport([], 0)

    kinds = GuestPreference.Kind.values
    counts = frame.groupby(['ingredient', 'kind']).size().unstack(fill_value=0)
    counts = counts.reindex(columns=kinds, fill_value=0)
    counts = counts.assign(total=counts.sum(axis=1)).reset_index()
    counts = counts.sort_values(['total', 'ingredient'], ascending=[False, True])

    return PreferenceReport(
        ingredients=[
            IngredientPreferenceCounts(*row)
            for row in counts[['ingredient', *kinds]].itertuples(index=False, name=None)
        ],
        guests_with_preferences=frame['guest_id'].nunique(),
    )


def render_preference_chart(ingredients: list[IngredientPreferenceCounts]) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator

    rows = ingredients[:CHART_INGREDIENT_LIMIT]
    positions = list(range(len(rows)))
    with _chart_lock:
        figure = Figure(figsize=(7, max(2.4, len(rows) * 0.4 + 1.6)), layout='constrained')
        canvas = FigureCanvasAgg(figure)
        axis = figure.subplots()
        offset = [0] * len(rows)
        for field, label, color in (
            ('likes', 'Любят', '#32664f'),
            ('dislikes', 'Не любят', '#ae622d'),
            ('excludes', 'Исключают', '#903f58'),
        ):
            widths = [getattr(row, field) for row in rows]
            axis.barh(positions, widths, left=offset, height=0.65, label=label, color=color)
            offset = [left + width for left, width in zip(offset, widths)]

        labels = [row.ingredient if len(row.ingredient) <= 30 else f'{row.ingredient[:29]}…' for row in rows]
        axis.set_yticks(positions, labels=labels)
        axis.invert_yaxis()
        axis.set_xlim(left=0)
        axis.xaxis.set_major_locator(MaxNLocator(integer=True))
        axis.set_xlabel('Число гостей')
        axis.set_axisbelow(True)
        axis.grid(axis='x', color='#e3e7df')
        axis.spines[['top', 'right', 'left']].set_visible(False)
        axis.tick_params(axis='y', length=0)
        axis.legend(loc='lower left', bbox_to_anchor=(0, 1), ncols=3, frameon=False)

        with BytesIO() as output:
            canvas.print_png(output)
            return output.getvalue()


def favorite_counts(event):
    return list(Dish.objects.filter(fans__event=event)
                .annotate(votes=Count('fans', distinct=True))
                .order_by('-votes', 'name', 'pk').values('pk', 'name', 'votes'))


def render_favorites(rows):
    import seaborn as sns
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator

    top = rows[:10]
    with _chart_lock:
        figure = Figure(figsize=(7, max(2, 0.54 * len(top) + 1)), layout='constrained')
        canvas = FigureCanvasAgg(figure)
        ax = figure.subplots()
        # Отдельная позиция для каждого рецепта, даже если названия совпадают.
        sns.barplot(x=[r['votes'] for r in top], y=list(range(len(top))),
                    orient='h', color='#892f3b', errorbar=None, ax=ax)
        ax.set_yticks(range(len(top)), [r['name'][:32] for r in top])
        ax.set_xlim(0, top[0]['votes'] * 1.18 + 0.3)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.bar_label(ax.containers[0], padding=4)
        ax.set_xlabel('Голосов за блюдо')
        sns.despine(ax=ax, left=True)
        with BytesIO() as output:
            canvas.print_png(output)
            return output.getvalue()
