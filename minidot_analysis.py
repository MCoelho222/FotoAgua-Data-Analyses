import numpy as np
import pandas as pd

READINGS_PER_DAY = 288  # one reading every 5 minutes


def full_days(df, min_coverage=0.8):
    """Group readings by day, keeping only days with at least `min_coverage` of the
    expected readings, so partial days do not distort daily statistics."""
    df = df.dropna()
    days = df.groupby(df.index.normalize())
    complete = days.size() >= min_coverage * READINGS_PER_DAY
    return [(day, g) for day, g in days if complete[day]]


def daily_means(df, min_coverage=0.8):
    """Daily mean of each column, for days with enough readings."""
    return pd.DataFrame({day: g.mean() for day, g in full_days(df, min_coverage)}).T


def do_saturation(temperature):
    """Dissolved oxygen at saturation (mg/l) in fresh water at 1 atm, from the water
    temperature in °C (Benson & Krause, 1984, as given in APHA Standard Methods 4500-O)."""
    tk = np.asarray(temperature) + 273.15
    return np.exp(-139.34411 + 1.575701e5 / tk - 6.642308e7 / tk**2
                  + 1.243800e10 / tk**3 - 8.621949e11 / tk**4)


def daily_cycles(df, min_coverage=0.8):
    """Daily cycle of T and DO for each full day:

    * T range and DO range: daily maximum minus minimum;
    * DO range from T: how much DO would change if only the temperature changed, through
      the solubility of oxygen (saturation at the daily minimum T minus at the maximum T);
    * r(T, DO): correlation between T and DO within the day;
    * hour of max T and hour of max DO.
    """
    rows = {}
    for day, g in full_days(df, min_coverage):
        rows[day] = {
            "T range": g["T"].max() - g["T"].min(),
            "DO range": g["DO"].max() - g["DO"].min(),
            "DO range from T": do_saturation(g["T"].min()) - do_saturation(g["T"].max()),
            "r(T, DO)": g["T"].corr(g["DO"]),
            "hour of max T": g["T"].idxmax().hour + g["T"].idxmax().minute / 60,
            "hour of max DO": g["DO"].idxmax().hour + g["DO"].idxmax().minute / 60,
        }
    return pd.DataFrame(rows).T


def clock_time(hours):
    """Format a time of day in decimal hours as HH:MM, for example 14.98 as "14:59"."""
    minutes = round(hours * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def hourly_profile(s):
    """Mean of a series for each hour of the day."""
    return s.groupby(s.index.hour).mean().rename_axis("hour")

