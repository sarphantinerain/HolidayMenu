from dataclasses import dataclass
from io import BytesIO
from threading import Lock

from pandas import DataFrame

from menu.models import Event, GuestPreference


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
