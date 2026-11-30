import numpy as np
import pandas as pd


def nrows_ncols_for_subplots(dfs_dict):
    """----------------------------------------------
    FUNCTION Defines the number of rows and cols for
    pyplot subplots figure
    -------------------------------------------------
    PARAMETER
    dfs_dict => the dict that has each subplot content
    in its keys
    --------------------------------------------------
    RETURN tuple => (rows: int64, cols: int64)
    -----------------------------------------------"""
    keys = list(dfs_dict.keys())
    s = len(keys)

    if s < 29:
        div = 4
    if s == 25:
        div = 5
    if s < 16:
        div = 3
    if s < 9:
        div = 2

    nrows = int(np.ceil(len(keys)/div))
    ncols = div

    return (nrows, ncols)



def break_gaps(df, max_gap=pd.Timedelta(hours=1)):
    """----------------------------------------------
    FUNCTION Inserts a NaN row inside every gap in the
    time index longer than max_gap, so line plots show
    the gap instead of a straight line across it
    -------------------------------------------------
    PARAMETERS
    df      => DataFrame with a sorted DatetimeIndex
    max_gap => pd.Timedelta; longest interval treated
    as continuous data
    -------------------------------------------------
    RETURN DataFrame with the NaN rows added
    -----------------------------------------------"""
    gaps = df.index.to_series().diff() > max_gap
    if not gaps.any():
        return df
    breaks = df.index[gaps.values] - pd.Timedelta(seconds=1)
    nan_rows = pd.DataFrame(np.nan, index=breaks, columns=df.columns)
    return pd.concat([df, nan_rows]).sort_index()
