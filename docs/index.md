# pysorteddict

Enriches Python with `SortedDict`, a sorted dictionary: a dictionary in which the keys are always in ascending order.
They are not sorted when queried; they are genuinely stored such that iterating over them yields a monotonically
increasing sequence. Needless to say, a given `SortedDict` instance only admits keys of a single type with a strict
ordering defined.

pysorteddict is implemented entirely in C++. `SortedDict` provides a Python interface to `std::map`.

:::{toctree}
:hidden:

installation
usage
documentation
performance
changelog
development
:::

<!--
Putting an HTML tag in a Markdown link containing an image is probably not a
good idea. Nesting inline attributes (a MyST Parser extension currently in
beta) probably isn't, either. The HTML document is generated exactly as
desired, though.
-->
[
[[![installation](_static/images/installation.svg)<br>Installation](installation)]{.card}
[[![usage](_static/images/usage.svg)<br>Usage](usage)]{.card}
[[![documentation](_static/images/documentation.svg)<br>Documentation](documentation)]{.card}
[[![performance](_static/images/performance.svg)<br>Performance](performance)]{.card}
[[![changelog](_static/images/changelog.svg)<br>Changelog](changelog)]{.card}
[[![development](_static/images/development.svg)<br>Development](development)]{.card}
]{.card-container}

## Why pysorteddict?

There are many sorted dictionary implementations for Python. Foremost among them is Sorted Containers, a mature library
which has seen use in real-world applications. (It also provides sorted list and set implementations, but those aren't
in the scope of pysorteddict.) So why use the sorted dictionary from pysorteddict instead of Sorted Containers?

pysorteddict has some rather attractive features which Sorted Containers does not have.

:::{details} pysorteddict is correct.
:class: notice

NaN is unconditionally rejected as a key.

In contrast, a `sortedcontainers.SortedDict` accepts NaN, resulting in an order of keys which cannot truly be
considered sorted.

:::{jupyter-execute}
:raises:

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    keys = [5.0, 1.8, 2.2, float("nan"), 6.3, 8.5, 3.8, 4.7]
    for key in keys:
        d[key] = None
        # The above line should raise if `key` is NaN.
    print([*d], end="\n\n")


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is stable under mutation during iteration.
:class: notice

Modifications are allowed during iteration. The results are consistent and well-defined.

In contrast, a `sortedcontainers.SortedDict` behaves improperly without reporting errors upon modification during
iteration.

:::{jupyter-execute}
:raises:

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    for key in range(4):
        d[key] = None
    for key in d:
        print(key)
        d.clear()
        # The above line should either terminate the loop or raise.
    print()


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is strongly typed.
:class: notice

Keys are not automatically converted between compatible types. For instance, although `0 == 0.0`, a
`pysorteddict.SortedDict` with integers keys will reject `0.0`.

In contrast, a `sortedcontainers.SortedDict` allows mixing integer and floating-point keys.
:::

:::{details} pysorteddict is strict.
:class: notice

Conceptually different keys are considered different. For instance, although `0 == False`, a `pysorteddict.SortedDict`
with integer keys will reject `False`.

In contrast, a `sortedcontainers.SortedDict` inherits the behaviour of Python, treating `0` as `False` and `1` as
`True`.
:::

:::{details} pysorteddict is robust.
:class: notice

Computations are relegated to the robust C++ sorted dictionary.

In contrast, a `sortedcontainers.SortedDict` is written in Python and uses a custom data structure.
:::
