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

pysorteddict has some rather attractive features. It upholds one of the tenets of Python, namely that programmers are
protected from incorrect usage (sometimes with exceptions) rather than made responsible for ensuring proper operation.
At the same time, power users may opt in to reduce some of those protections in exchange for advanced usage.

:::{details} pysorteddict is coherent.
:class: notice

Consistency of the internal state is enforced by rejecting NaN as a key unconditionally.

In contrast, a `sortedcontainers.SortedDict` makes it the programmer's responsibility to ensure a total order. Nothing
stops NaN from being inserted, resulting in an order of keys which cannot truly be considered sorted.

:::{jupyter-execute}
:raises:

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    keys = [5.0, 1.8, 2.2, float("nan"), 6.3, 8.5, 3.8, 4.7]
    for key in keys:
        # This should raise if `key` is NaN.
        d[key] = None
    print([*d], end="\n\n")


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is stable under mutation during iteration.
:class: notice

Attempting modification during iteration has consistent and well-defined results.

In contrast, a `sortedcontainers.SortedDict` makes it the programmer's responsibility to avoid modifying it while
iterating over it. Nothing stops that, and it thereby behaves improperly, sometimes without reporting errors and
yielding keys which do not exist or missing keys which do exist. (The documentation is vague about what happens when.)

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
        # This should either terminate the loop or raise.
        d.clear()
    print()


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is flexible.
:class: notice

Supported key types are types from the standard library which have a total order. However, power users may opt in to an
unsafe mode which trades that restriction for the freedom to pick any key type, even an unhashable one.

In contrast, a `sortedcontainers.SortedDict` has only one operating mode (analogous to the aforementioned usafe mode of
`pysorteddict.SortedDict`). Even then, it does not support unhashable key types.

:::{jupyter-execute}
:raises:

import os

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    d[[]] = None
    d[[""]] = None
    print(d, end="\n\n")


os.environ["PYSORTEDDICT_ALLOW_ANY_KEY_TYPE"] = "1"
verify(pysorteddict.SortedDict())
verify(sortedcontainers.SortedDict())
:::
:::

:::{jupyter-execute}
:hide-code:

import os

del os.environ["PYSORTEDDICT_ALLOW_ANY_KEY_TYPE"]
:::

:::{details} pysorteddict is strongly typed.
:class: notice

Conceptually different keys are considered different.

In contrast, a `sortedcontainers.SortedDict` inherits the behaviour of Python, treating `0` as `False` and `1` as
`True`.

:::{jupyter-execute}
:raises:

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    d[1.0] = None
    # Allowing this is debatable in a sorted dictionary.
    print(d[True], end="\n\n")


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is strict.
:class: notice

Keys are not automatically converted between compatible types.

In contrast, a `sortedcontainers.SortedDict` allows mixing integer and floating-point keys, breaking the integrity in
some edge cases. For instance, 10<sup>308</sup> + 1 is placed before 10.0<sup>308</sup> − 1 because of floating-point
precision loss.

:::{jupyter-execute}
:raises:

import pysorteddict
import sortedcontainers


def verify(d):
    print(d.__class__)
    d[10**308 + 1] = None
    d[10.0**308 - 1] = None
    print([*d][1], end="\n\n")


verify(sortedcontainers.SortedDict())
verify(pysorteddict.SortedDict())
:::
:::

:::{details} pysorteddict is robust.
:class: notice

Computations are relegated to the robust C++ sorted dictionary.

In contrast, a `sortedcontainers.SortedDict` is written in Python and uses a custom data structure.
:::
