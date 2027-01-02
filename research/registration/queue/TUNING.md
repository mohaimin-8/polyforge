# H12's tuning, before its protocol

Written by `research/registration/queue_effort.py` from the choices of the rounds (`queue/*.json`) and the third round's first look (`queue/looked.csv.gz`). Every planner had the same effort at every load. The workloads are WP9's tuning workloads, so nothing here is a result.

## What the rounds gained

The mean J of the choice over the 60 tuning workloads after every round, and the last headroom:

| load | planner | round 1 | round 2 | round 3 | round 4 | round 5 | headroom |
|---|---|---:|---:|---:|---:|---:|---:|
| load 1 | unseen | 0.1865 | 0.1859 | 0.1859 | 0.1858 | 0.1858 | 0.37 |
| load 1 | told | 0.1852 | 0.1850 | 0.1850 | 0.1850 | 0.1850 | 0.50 |
| load 1 | fresh | 0.1856 | 0.1856 | 0.1856 | 0.1856 | 0.1856 | 1.44 |
| load 1 | ahead | 0.1853 | 0.1853 | 0.1853 | 0.1853 | 0.1853 | 1.24 |
| load 1 | sees | 0.1851 | 0.1851 | 0.1851 | 0.1851 | 0.1851 | 1.20 |
| load 2 | unseen | 0.2009 | 0.2009 | 0.1947 | 0.1947 | 0.1947 | 0.79 |
| load 2 | told | 0.1966 | 0.1948 | 0.1948 | 0.1938 | 0.1938 | 0.56 |
| load 2 | fresh | 0.1990 | 0.1990 | 0.1990 | 0.1990 | 0.1990 | 2.28 |
| load 2 | ahead | 0.1966 | 0.1962 | 0.1962 | 0.1958 | 0.1958 | 1.12 |
| load 2 | sees | 0.1941 | 0.1941 | 0.1941 | 0.1940 | 0.1940 | 1.12 |
| load 4 | unseen | 0.2444 | 0.2384 | 0.2288 | 0.2275 | 0.2275 | 0.94 |
| load 4 | told | 0.2251 | 0.2199 | 0.2180 | 0.2169 | 0.2169 | 0.52 |
| load 4 | fresh | 0.2604 | 0.2604 | 0.2589 | 0.2589 | 0.2589 | 1.65 |
| load 4 | ahead | 0.2310 | 0.2308 | 0.2302 | 0.2302 | 0.2302 | 1.19 |
| load 4 | sees | 0.2161 | 0.2161 | 0.2147 | 0.2147 | 0.2147 | 0.96 |
| load 8 | unseen | 0.3100 | 0.3060 | 0.3016 | 0.3016 | 0.3016 | 0.83 |
| load 8 | told | 0.2896 | 0.2762 | 0.2703 | 0.2689 | 0.2689 | 0.59 |
| load 8 | fresh | 0.3859 | 0.3859 | 0.3859 | 0.3859 | 0.3859 | 1.63 |
| load 8 | ahead | 0.3023 | 0.3023 | 0.3023 | 0.3023 | 0.3023 | 1.20 |
| load 8 | sees | 0.2711 | 0.2711 | 0.2682 | 0.2682 | 0.2682 | 0.96 |
| load 16 | unseen | 0.5278 | 0.5278 | 0.4902 | 0.4902 | 0.4902 | 0.81 |
| load 16 | told | 0.5057 | 0.4585 | 0.4082 | 0.4082 | 0.4082 | 0.52 |
| load 16 | fresh | 0.6459 | 0.6436 | 0.6402 | 0.6051 | 0.6051 | 4.44 |
| load 16 | ahead | 0.4683 | 0.4683 | 0.4629 | 0.4629 | 0.4629 | 1.18 |
| load 16 | sees | 0.4008 | 0.4007 | 0.3933 | 0.3933 | 0.3933 | 1.00 |

The last round took 0.0% at most from the mean J of a planner (`unseen` at load 8).

## What the sight of the queue is worth, round by round

How much higher the mean J is without the sight than with it, for the two planners with one law:

| load | law | round 1 | round 2 | round 3 | round 4 | round 5 |
|---|---|---:|---:|---:|---:|---:|
| load 1 | the plant's | +0.1% | +0.1% | +0.1% | +0.1% | +0.1% |
| load 1 | the registered | +0.7% | +0.5% | +0.5% | +0.4% | +0.4% |
| load 2 | the plant's | +1.3% | +1.1% | +1.1% | +0.9% | +0.9% |
| load 2 | the registered | +2.2% | +3.1% | -0.0% | +0.5% | +0.5% |
| load 4 | the plant's | +6.9% | +6.8% | +7.2% | +7.2% | +7.2% |
| load 4 | the registered | +8.6% | +8.4% | +4.9% | +4.8% | +4.8% |
| load 8 | the plant's | +11.5% | +11.5% | +12.7% | +12.7% | +12.7% |
| load 8 | the registered | +7.1% | +10.8% | +11.6% | +12.2% | +12.2% |
| load 16 | the plant's | +16.8% | +16.9% | +17.7% | +17.7% | +17.7% |
| load 16 | the registered | +4.4% | +15.1% | +20.1% | +20.1% | +20.1% |

## And with less effort

The same difference if only the best of k configurations drawn in the third round were known, on average over every way to take k of the 64:

| load | law | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| load 1 | the plant's | +0.1% | +0.2% | +0.2% | +0.1% | +0.1% | +0.1% | +0.1% |
| load 1 | the registered | -0.3% | -0.1% | +0.1% | +0.3% | +0.3% | +0.3% | +0.3% |
| load 2 | the plant's | +4.1% | +4.0% | +3.1% | +2.1% | +1.6% | +1.6% | +1.5% |
| load 2 | the registered | +3.8% | +4.0% | +3.7% | +2.9% | +1.9% | +0.8% | -0.6% |
| load 4 | the plant's | +16.2% | +13.3% | +10.2% | +8.2% | +7.1% | +6.3% | +6.0% |
| load 4 | the registered | +8.5% | +8.7% | +8.3% | +7.4% | +6.1% | +4.4% | +2.5% |
| load 8 | the plant's | +37.5% | +29.6% | +21.1% | +17.3% | +16.2% | +16.1% | +16.0% |
| load 8 | the registered | +13.0% | +11.9% | +11.6% | +11.4% | +11.0% | +11.1% | +11.9% |
| load 16 | the plant's | +35.0% | +32.0% | +25.8% | +22.3% | +20.6% | +19.4% | +18.7% |
| load 16 | the registered | +12.7% | +12.8% | +14.1% | +16.4% | +19.3% | +21.6% | +23.1% |
