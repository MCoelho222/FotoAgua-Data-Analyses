import pandas as pd

# Readings disturbed by field visits, read from plots of each visit day (local time).
# `sensors` is a site ("lr" or "pv1", both depths) or a single sensor name.
# None means the start or the end of the record.
FIELD_VISITS = pd.DataFrame([
    ("lr",      None,               "2022-10-27 11:00"),  # deployment
    ("pv1",     None,               "2022-10-27 12:45"),
    ("lr",      "2022-12-16 10:05", "2022-12-16 10:35"),
    ("pv1",     "2022-12-16 10:30", "2022-12-16 11:30"),
    ("lr",      "2023-01-26 10:45", "2023-01-26 11:50"),
    ("pv1",     "2023-01-26 12:05", "2023-01-26 12:40"),
    ("pv1_sup", "2023-01-26 08:15", "2023-01-26 08:45"),  # record restarts after a gap
    ("lr",      "2023-02-16 13:15", "2023-02-16 14:00"),
    ("pv1",     "2023-02-16 15:15", "2023-02-16 16:00"),
    ("lr",      "2023-03-15 08:45", "2023-03-15 10:05"),
    ("pv1",     "2023-03-15 10:40", "2023-03-15 11:55"),
    ("lr",      "2023-04-20 13:20", None),                # retrieval
    ("pv1",     "2023-04-20 11:25", None),
], columns=["sensors", "start", "end"])


class MinidotCleaner:
    """Cleans the temperature (T) and dissolved oxygen (DO) series of the miniDOT sensors.

    Each remove_* method replaces the values that fail its check with NaN (the timestamp
    is kept) and returns the number of values it removed, per variable and sensor.
    The cleaned data is in `data`, and `summary()` lists what each step removed.
    """

    VARIABLES = ["T", "DO"]

    def __init__(self, data):
        """data: dict of sensor name -> DataFrame with a DatetimeIndex and T and DO columns."""
        self.data = {name: df[self.VARIABLES].copy() for name, df in data.items()}
        self.spike_events = None
        self._removed = {}

    def remove_non_numeric(self):
        """Values in T or DO that are not numbers, for example text written by the sensor."""
        masks = {}
        for name, df in self.data.items():
            numeric = df.apply(pd.to_numeric, errors="coerce")
            masks[name] = df.notna() & numeric.isna()
            self.data[name] = numeric
        return self._record("non-numeric", masks)

    def remove_do_out_of_range(self, low=0, high=20):
        """DO below `low` or above `high` (mg/l)."""
        masks = {}
        for name, df in self.data.items():
            mask = pd.DataFrame(False, index=df.index, columns=self.VARIABLES)
            mask["DO"] = (df["DO"] < low) | (df["DO"] > high)
            masks[name] = mask
        return self._apply("DO out of range", masks)

    def remove_field_visits(self, windows=FIELD_VISITS):
        """Readings inside the field-visit windows. A window applies to a sensor when its
        `sensors` value is the sensor's name or its site ("lr" or "pv1")."""
        masks = {}
        for name, df in self.data.items():
            index = df.index
            in_window = pd.Series(False, index=index)
            for sensors, start, end in windows.itertuples(index=False):
                if sensors in (name, name.split("_")[0]):
                    start = pd.Timestamp(start) if start else index[0]
                    end = pd.Timestamp(end) if end else index[-1]
                    in_window |= (index >= start) & (index <= end)
            masks[name] = pd.DataFrame({var: in_window for var in self.VARIABLES})
        return self._apply("field visits", masks)

    def longest_runs(self):
        """Longest run of identical consecutive values, per variable and sensor."""
        return pd.DataFrame({
            name: df.apply(_run_lengths).max() for name, df in self.data.items()
        }).rename_axis("longest run (readings)")

    def remove_repeated_values(self, max_repeats=12):
        """Runs of `max_repeats` or more identical consecutive values (a stuck sensor)."""
        masks = {name: df.apply(_run_lengths) >= max_repeats for name, df in self.data.items()}
        return self._apply("repeated values", masks)

    def remove_spikes(self, spike_limit=None, jump_limit=None, max_duration=pd.Timedelta(hours=2)):
        """Two kinds of spike, with limits per 5-minute step:

        * single-reading spikes: a reading that differs from both neighbours by more than
          `spike_limit`, in the same direction;
        * disturbances: a jump larger than `jump_limit`, after which the series returns to
          within `jump_limit / 2` of its earlier level within `max_duration`, or the record
          ends. Checked forwards and backwards in time.

        A temperature spike means the sensor was out of the water, so DO is removed too.
        The removed readings, grouped into events, are stored in `spike_events`.
        """
        spike_limit = spike_limit or {"T": 1.0, "DO": 2.0}
        jump_limit = jump_limit or {"T": 2.0, "DO": 4.0}
        masks = {}
        for name, df in self.data.items():
            mask = pd.DataFrame(False, index=df.index, columns=self.VARIABLES)
            for var in self.VARIABLES:
                mask[var] |= _single_spikes(df[var], spike_limit[var]).reindex(df.index, fill_value=False)
                mask[var] |= _disturbances(df[var], jump_limit[var], max_duration).reindex(df.index, fill_value=False)
            mask["DO"] |= mask["T"]
            masks[name] = mask
        events = {name: _events(mask & self.data[name].notna()) for name, mask in masks.items()}
        events = {name: e for name, e in events.items() if len(e)}
        self.spike_events = pd.concat(events, names=["sensor", "event"]) if events else pd.DataFrame()
        return self._apply("spikes", masks)

    def summary(self):
        """Values removed by each step, per variable and sensor, with the total."""
        table = pd.concat(self._removed, names=["step", "variable"])
        total = table.groupby(level="variable", sort=False).sum()
        total.index = pd.MultiIndex.from_product([["total"], total.index], names=["step", "variable"])
        return pd.concat([table, total])

    def _apply(self, step, masks):
        """Set the masked values to NaN, counting only values that were not NaN already."""
        masks = {name: mask & self.data[name].notna() for name, mask in masks.items()}
        for name, mask in masks.items():
            self.data[name] = self.data[name].mask(mask)
        return self._record(step, masks)

    def _record(self, step, masks):
        removed = pd.DataFrame({name: mask.sum() for name, mask in masks.items()}).rename_axis("values removed")
        self._removed[step] = removed
        return removed


def _run_lengths(s):
    """Length of the run of identical consecutive values each reading belongs to (0 for NaN)."""
    run_id = (s != s.shift()).cumsum()
    return s.groupby(run_id).transform("size").where(s.notna(), 0)


def _single_spikes(s, limit):
    """Readings that differ from both neighbours by more than `limit`, in the same direction."""
    s = s.dropna()
    prev, nxt = s - s.shift(1), s - s.shift(-1)
    return ((prev > limit) & (nxt > limit)) | ((prev < -limit) & (nxt < -limit))


def _disturbances(s, limit, max_duration):
    """Readings after a jump larger than `limit`, until the series returns to within limit / 2
    of the level before the jump. Only flagged if it returns within `max_duration` or the
    record ends; otherwise the jump is treated as a real change. Runs forwards and backwards."""
    s = s.dropna()
    flags = pd.Series(False, index=s.index)
    for x in (s, s[::-1]):
        values, times = x.to_numpy(), x.index
        i = 1
        while i < len(values):
            if abs(values[i] - values[i - 1]) > limit:
                before, j = values[i - 1], i
                while (j < len(values) and abs(values[j] - before) > limit / 2
                       and abs(times[j] - times[i]) <= max_duration):
                    j += 1
                if j == len(values) or abs(values[j] - before) <= limit / 2:
                    flags.loc[times[i:j]] = True
                    i = j
                    continue
            i += 1
    return flags


def _events(mask):
    """Group consecutive flagged readings into events."""
    flagged = mask.any(axis=1)
    event_id = (flagged != flagged.shift()).cumsum()[flagged]
    return pd.DataFrame([
        {"start": g.index[0], "end": g.index[-1], "readings": len(g),
         **{f"{var} removed": int(mask.loc[g.index, var].sum()) for var in mask}}
        for _, g in event_id.groupby(event_id)
    ])
