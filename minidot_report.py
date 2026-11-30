"""Helpers for the executive summary notebook: load the cleaned data, compute the key
numbers and draw the summary figures, so the notebook itself only shows the results."""
import warnings

import matplotlib.pyplot as plt
import pandas as pd

from minidot_analysis import daily_cycles, daily_means, hourly_profile
from minidot_cleaning import FIELD_VISITS, MinidotCleaner
from minidot_concat import concat_minidot
from plot_services import break_gaps

SENSORS = ["lr_sup", "pv1_sup", "lr_fundo", "pv1_fundo"]
COLUMNS = {"  T (deg C)": "T", "  DO (mg/l)": "DO"}
SITE_STYLE = {"lr": ("LR (reference)", "tab:blue"), "pv1": ("PV1 (under the PV plant)", "tab:red")}
BOTTOM_START = "2023-03-16"  # the LR bottom sensor is unreliable before the 15 March visit
HYPOXIA = 2.0  # mg/l
VISIT_DAYS = sorted({pd.Timestamp(t).normalize() for t in FIELD_VISITS["start"].dropna()} | {pd.Timestamp("2022-10-27")})


def load_clean_data(trim_bottom=True):
    """Load the four sensors, keep T and DO, apply all the cleaning steps of the findings
    notebook and, if `trim_bottom`, keep the bottom sensors only from 16 March 2023."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        raw = concat_minidot()
    cleaner = MinidotCleaner({name: raw[name].rename(columns=COLUMNS) for name in SENSORS})
    cleaner.remove_non_numeric()
    cleaner.remove_do_out_of_range(low=0, high=20)
    cleaner.remove_field_visits()
    cleaner.remove_repeated_values(max_repeats=12)
    cleaner.remove_spikes()
    if not trim_bottom:
        return cleaner.data
    return {name: df.loc[BOTTOM_START:] if name.endswith("_fundo") else df
            for name, df in cleaner.data.items()}


def key_numbers(data):
    """Headline numbers for the reference site (LR) and the site under the panels (PV1)."""
    surface = {site: daily_means(data[f"{site}_sup"]) for site in ("lr", "pv1")}
    both_days = surface["lr"].index.intersection(surface["pv1"].index)
    april = {site: daily_cycles(data[f"{site}_sup"].loc["2023-04"])["DO range"].mean() for site in ("lr", "pv1")}
    bottom = {site: data[f"{site}_fundo"].dropna() for site in ("lr", "pv1")}
    rows = {
        "Surface, mean temperature (°C)": {s: surface[s].loc[both_days, "T"].mean() for s in surface},
        "Surface, mean DO (mg/l)": {s: surface[s].loc[both_days, "DO"].mean() for s in surface},
        "Surface, mean daily DO swing in April (mg/l)": april,
        "Bottom, mean temperature (°C)": {s: bottom[s]["T"].mean() for s in bottom},
        "Bottom, mean DO (mg/l)": {s: bottom[s]["DO"].mean() for s in bottom},
        f"Bottom, time with DO below {HYPOXIA:g} mg/l (%)": {s: 100 * (bottom[s]["DO"] < HYPOXIA).mean() for s in bottom},
        "Bottom, time with DO below 4 mg/l (%)": {s: 100 * (bottom[s]["DO"] < 4).mean() for s in bottom},
    }
    table = pd.DataFrame(rows).T.rename(columns={"lr": "LR (reference)", "pv1": "PV1 (under the PV plant)"})
    table["PV1 − LR"] = table.iloc[:, 1] - table.iloc[:, 0]
    return table.round(2)


def plot_bottom_oxygen(data):
    """Bottom DO at both sites: 30-minute means over time, and the average daily cycle."""
    fig, (ax_time, ax_day) = plt.subplots(1, 2, figsize=(15, 4.5), gridspec_kw={"width_ratios": [2.2, 1]})
    for site, (label, color) in SITE_STYLE.items():
        df = data[f"{site}_fundo"]
        half_hour = break_gaps(df.resample("30min").mean().dropna())
        ax_time.plot(half_hour.index, half_hour["DO"], color=color, linewidth=0.8, label=label)
        ax_day.plot(hourly_profile(df["DO"]), color=color, marker="o", markersize=3, label=label)
    for ax in (ax_time, ax_day):
        ax.axhline(HYPOXIA, color="gray", linestyle="--", linewidth=1)
        ax.set_ylabel("Dissolved oxygen (mg/l)")
        ax.set_ylim(bottom=0)
        ax.grid(alpha=0.3)
    ax_time.text(ax_time.get_xlim()[0], HYPOXIA + 0.15, f"  {HYPOXIA:g} mg/l", color="gray", fontsize=9)
    ax_time.set_title("Bottom DO, 16 March to 20 April 2023")
    ax_time.legend(loc="lower left")
    ax_day.set_title("Average daily cycle")
    ax_day.set_xlabel("Hour of the day")
    ax_day.set_xticks(range(0, 24, 3))
    fig.autofmt_xdate()
    fig.tight_layout()
    plt.show()


def plot_surface_oxygen(data):
    """Surface DO: the daily swing (maximum minus minimum) over the whole record, and the
    readings during the largest swings, in April 2023."""
    fig, (ax_range, ax_april) = plt.subplots(2, 1, figsize=(15, 7))
    for site, (label, color) in SITE_STYLE.items():
        df = data[f"{site}_sup"]
        daily_range = daily_cycles(df)["DO range"].asfreq("D")
        ax_range.plot(daily_range.index, daily_range, color=color, marker=".", linewidth=0.8, label=label)
        april = break_gaps(df.loc["2023-04-08":"2023-04-19"])
        ax_april.plot(april.index, april["DO"], color=color, linewidth=0.8, label=label)
    ax_range.set_title("Daily DO swing at the surface (daily maximum minus minimum)")
    ax_range.set_ylabel("mg/l")
    ax_range.legend(loc="upper left")
    ax_april.set_title("Surface DO, 8 to 19 April 2023")
    ax_april.set_ylabel("Dissolved oxygen (mg/l)")
    for ax in (ax_range, ax_april):
        ax.grid(alpha=0.3)
    fig.tight_layout()
    plt.show()


def plot_surface_differences(data):
    """Monthly mean of the daily difference PV1 − LR at the surface, for T and DO."""
    difference = (daily_means(data["pv1_sup"]) - daily_means(data["lr_sup"])).dropna()
    monthly = difference.resample("MS").mean()
    labels = monthly.index.strftime("%b %Y")
    fig, axes = plt.subplots(1, 2, figsize=(14, 3.8), sharex=True)
    for ax, var, unit, title in zip(axes, ("T", "DO"), ("°C", "mg/l"), ("Temperature", "Dissolved oxygen")):
        ax.bar(labels, monthly[var], color="tab:red")
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_title(f"{title}: PV1 minus LR, surface")
        ax.set_ylabel(unit)
        ax.grid(alpha=0.3, axis="y")
        ax.tick_params(axis="x", rotation=45)
    low, high = min(monthly.min().min(), 0), max(monthly.max().max(), 0)
    margin = 0.15 * (high - low)
    for ax in axes:  # same scale on both, to show how small the T difference is
        ax.set_ylim(low - margin, high + margin)
    fig.tight_layout()
    plt.show()


def plot_data_availability():
    """Days with usable data per sensor after cleaning (at least 80% of the readings), with the
    field visits and the bottom period excluded from the analysis."""
    data = load_clean_data(trim_bottom=False)
    names = {"lr_sup": "LR surface", "pv1_sup": "PV1 surface", "lr_fundo": "LR bottom", "pv1_fundo": "PV1 bottom"}
    start, end = min(df.index[0] for df in data.values()).normalize(), max(df.index[-1] for df in data.values())
    days = pd.date_range(start, end.normalize(), freq="D")
    fig, ax = plt.subplots(figsize=(15, 3.2))
    for row, (name, label) in enumerate(names.items()):
        counts = data[name]["DO"].dropna().resample("D").count().reindex(days, fill_value=0)
        usable = counts >= 0.8 * 288
        color = SITE_STYLE[name.split("_")[0]][1]
        ax.broken_barh([(day, pd.Timedelta(days=1)) for day in days[usable]], (row - 0.35, 0.7), color=color)
        if name.endswith("_fundo"):
            ax.broken_barh([(start, pd.Timestamp(BOTTOM_START) - start)], (row - 0.45, 0.9),
                           facecolor="none", edgecolor="gray", hatch="///", linewidth=0)
    for day in VISIT_DAYS:
        ax.axvline(day, color="black", linestyle=":", linewidth=1)
    ax.set_yticks(range(len(names)), names.values())
    ax.invert_yaxis()
    ax.set_title("Usable days per sensor (dotted lines: field visits; hatched: bottom data excluded from the analysis)")
    ax.grid(alpha=0.3, axis="x")
    fig.tight_layout()
    plt.show()
