# What was tried before WP11c was registered

These scripts chose the form of WP11c's model (`../PROTOCOL_V3.md`, section 2). They ran in the night
before its registration, on the 40 cells of WP11 and WP11b, which had been measured in November, and
with the parameters of November's own loops. So every number they print was seen before the protocol,
and none of them validates anything. They are kept as they were written: working scripts, not tested
code. `OUTPUT.txt` holds what each of them prints.

| script | what it tries |
|---|---|
| `explore.py` | every request simulated: a queue per pod, a shared processor, the proxy picking among two different pods |
| `explore2.py` | the same with the sizes of the requests computed from the lengths of the cell's own prompts |
| `gamma.py` | the same with other values of `gamma` |
| `hybrid.py` | the same with Envoy's real pick, which can draw one pod twice, and with the speed-up of four requests 5% higher and lower; the registered step model plus a backlog, plus the shared processor, plus both |
| `fluid.py` | a mean flow from the counts per 10 s step, with the spread of the sizes on the service alone or on the whole stay |
| `fluid2.py` | that flow with the arrivals in lumps, of requests or of work, and with other values of `gamma` |
| `variants2.py`, `tagged.py` | four laws for the stay of a request in that flow; `arrival` became the protocol's `steps` |

`explore.py` to `fluid2.py` take the folder `testbed` as their argument; `variants2.py` takes this
folder's parent, a file of parameters, a number of processes and an output file. `explore2.py` needs
the calibration's prompts and `variants2.py` the prompts' vectors, which are not in the repository.
