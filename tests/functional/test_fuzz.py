import bisect
import re
import string
import sys
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from ipaddress import IPv4Address, IPv4Interface, IPv4Network, IPv6Address, IPv6Interface, IPv6Network
from pathlib import Path, PurePath
from typing import Any
from uuid import UUID

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule
from hypothesis.strategies import SearchStrategy

from pysorteddict import SortedDict

settings.register_profile("default", max_examples=300, stateful_step_count=150)


strategy_mapping = {
    bool: st.booleans(),
    bytes: st.binary(),
    float: st.floats(allow_nan=False),
    int: st.integers(),
    str: st.text(alphabet=string.printable),
    date: st.dates(),
    timedelta: st.timedeltas(),
    Decimal: st.decimals(allow_nan=False),
    Fraction: st.fractions(),
    IPv4Address: st.ip_addresses(v=4),
    IPv4Interface: st.from_type(IPv4Interface),
    IPv4Network: st.from_type(IPv4Network),
    IPv6Address: st.ip_addresses(v=6),
    IPv6Interface: st.from_type(IPv6Interface),
    IPv6Network: st.from_type(IPv6Network),
    type(Path()): st.builds(Path, st.text(alphabet=string.ascii_lowercase + "/")),
    type(PurePath()): st.builds(PurePath, st.text(alphabet=string.ascii_lowercase + "/")),
    # The representation of objects of this type in Python is different from
    # that when using the C++ API. I must resolve that difference first.
    # st.builds(time.localtime, st.integers(min_value=0, max_value=2**30)),
    UUID: st.uuids(),
}
strategy_mapping_complement = {
    tp: st.one_of(other_strat for other_tp, other_strat in strategy_mapping.items() if other_tp is not tp)
    for tp in strategy_mapping
}
supported_key_types = st.sampled_from([*strategy_mapping])
unsupported_key_types = st.sampled_from([bytearray, list, memoryview, tuple])
supported_keys = st.one_of(strategy_mapping.values())
unsupported_keys = st.tuples(st.floats(), st.integers())
all_keys = st.one_of(supported_keys, unsupported_keys)


def prec_key_type_not_set(self) -> bool:
    return self.key_type is None


def prec_key_type_set(self) -> bool:
    return not prec_key_type_not_set(self)


def prec_key_type_admits_nan(self) -> bool:
    return any(self.key_type is key_type for key_type in [float, Decimal])


def prec_keys_not_empty(self) -> bool:
    return bool(self.sorted_keys)


def prec_active_iterators_not_empty(self) -> bool:
    return bool(self.active_iterators)


def prec_active_iterators_empty(self) -> bool:
    return not prec_active_iterators_not_empty(self)


def prec_inactive_iterators_not_empty(self) -> bool:
    return bool(self.inactive_iterators)


def prec_active_iterators_locked_no_keys(self) -> bool:
    return all(iterator.locked_key is None for iterator in self.active_iterators)


def prec_active_iterators_locked_some_keys(self) -> bool:
    return not prec_active_iterators_locked_no_keys(self)


def prec_active_iterators_locked_not_all_keys(self) -> bool:
    return len({iterator.locked_key for iterator in self.active_iterators if iterator.locked_key is not None}) < len(
        self.sorted_keys
    )


def rule_key_type_wrong() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.sampled_from([key_type for key_type in strategy_mapping if key_type is not self.key_type])
    )


def rule_key_wrong_type() -> SearchStrategy:
    return st.runner().flatmap(lambda self: strategy_mapping_complement[self.key_type])


def rule_key_right_type() -> SearchStrategy:
    return st.runner().flatmap(lambda self: strategy_mapping[self.key_type])


def rule_key_exists() -> SearchStrategy:
    return st.runner().flatmap(lambda self: st.sampled_from(self.sorted_keys))


def rule_key_is_nan() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.just(self.key_type("nan"))
        if self.key_type is not None
        else st.sampled_from((float("nan"), Decimal("nan")))
    )


def rule_sorted_dict_or_sorted_dict_keys() -> SearchStrategy:
    return st.runner().flatmap(lambda self: st.sampled_from((self.sorted_dict, self.sorted_dict_keys)))


def rule_sorted_dict_items_or_keys_or_values() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.sampled_from((self.sorted_dict_items, self.sorted_dict_keys, self.sorted_dict_values))
    )


def rule_sorted_dict_or_sorted_dict_items_or_keys_or_values() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.sampled_from(
            (self.sorted_dict, self.sorted_dict_items, self.sorted_dict_keys, self.sorted_dict_values)
        )
    )


def rule_locked_key() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.sampled_from(
            [iterator.locked_key for iterator in self.active_iterators if iterator.locked_key is not None]
        )
    )


def rule_unlocked_key() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.sampled_from(
            [key for key in self.sorted_keys if key not in {iterator.locked_key for iterator in self.active_iterators}]
        )
    )


def rule_active_iterator() -> SearchStrategy:
    return st.runner().flatmap(lambda self: st.sampled_from(self.active_iterators))


def rule_inactive_iterator() -> SearchStrategy:
    return st.runner().flatmap(lambda self: st.sampled_from(self.inactive_iterators))


def rule_invalid_position() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.one_of(
            st.integers(min_value=-sys.maxsize - 1, max_value=-(keys_len := len(self.sorted_keys)) - 1),
            st.integers(min_value=keys_len, max_value=sys.maxsize),
        )
    )


def rule_valid_position() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.integers(min_value=-(keys_len := len(self.sorted_keys)), max_value=keys_len - 1)
    )


def rule_valid_slice() -> SearchStrategy:
    return st.runner().flatmap(lambda self: st.slices(len(self.sorted_keys)))


def rule_items_unsupported() -> SearchStrategy:
    return st.lists(st.tuples(unsupported_keys, st.integers()), min_size=1, max_size=10)


def rule_items_wrong_type() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.lists(
            st.tuples(strategy_mapping_complement[self.key_type], st.integers()), min_size=1, max_size=10
        )
    )


def rule_items_right_type() -> SearchStrategy:
    return st.runner().flatmap(
        lambda self: st.lists(st.tuples(strategy_mapping[self.key_type], st.integers()), min_size=1, max_size=10)
    )


def rule_items_supported() -> SearchStrategy:
    # Pick a supported key type by sampling the available strategies. Then
    # generate lists containing items in which the first element is always of
    # that type.
    return st.sampled_from([*strategy_mapping.values()]).flatmap(
        lambda strat: st.lists(st.tuples(strat, st.integers()), min_size=1, max_size=10)
    )


def rule_items_float() -> SearchStrategy:
    return st.lists(st.tuples(strategy_mapping[float], st.integers()), min_size=1, max_size=10)


class IteratorWrapper:
    def __init__(self, iterator: Iterator, *, fwd: bool, sorted_keys: list[Any]):
        self.iterator = iterator
        self.fwd = fwd
        self.sorted_keys = sorted_keys
        if not self.sorted_keys:
            self.active = False
            return
        self.active = True
        if self.fwd:
            self.locked_key = self.sorted_keys[0]
        else:
            self.locked_key = None

    def next(self):
        # It shall be an error to call this method on inactive iterators.
        if self.fwd:
            return self.next_fwd()
        return self.next_rev()

    def next_fwd(self):
        # Forward iterators yield the locked key and then lock the next key.
        next_key = self.locked_key
        observed = next(self.iterator)
        try:
            self.locked_key = self.sorted_keys[bisect.bisect_right(self.sorted_keys, self.locked_key)]
        except IndexError:
            self.active = False
        return next_key, observed

    def next_rev(self):
        # Reverse iterators lock the key they just yielded. The difference is
        # due to the way C++ reverse iterators work.
        if self.locked_key is None:
            # Nothing has been yielded yet.
            self.locked_key = self.sorted_keys[-1]
        elif (idx := bisect.bisect_left(self.sorted_keys, self.locked_key)) != 0:
            self.locked_key = self.sorted_keys[idx - 1]
        else:
            # This edge case is tested in another file.
            self.active = False
            return None, None
        next_key = self.locked_key
        observed = next(self.iterator)
        if self.locked_key == self.sorted_keys[0]:
            # All keys have been yielded.
            self.active = False
        return next_key, observed


class FuzzMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.reinitialise([])

    def reinitialise(self, items):
        self.key_type = type(items[0][0]) if items else None
        self.sorted_keys = sorted(item[0] for item in items)
        self.normal_dict = dict(items)
        self.sorted_dict = SortedDict(items)
        self.sorted_dict_items = self.sorted_dict.items()
        self.sorted_dict_keys = self.sorted_dict.keys()
        self.sorted_dict_values = self.sorted_dict.values()
        self.active_iterators = []
        self.inactive_iterators = []

    def key_to_item_or_key_or_value(self, key, obj):
        obj_class_name = obj.__class__.__name__
        if "Items" in obj_class_name:
            return key, self.normal_dict[key]
        if "Keys" in obj_class_name:
            return key
        if "Values" in obj_class_name:
            return self.normal_dict[key]
        raise NotImplementedError(obj_class_name)

    @invariant()
    def always(self):
        sorted_normal_dict = dict(sorted(self.normal_dict.items()))
        sorted_normal_dict_items_list = [*sorted_normal_dict.items()]
        sorted_normal_dict_keys_list = [*sorted_normal_dict]
        sorted_normal_dict_values_list = [*sorted_normal_dict.values()]
        assert repr(self.sorted_dict) == f"SortedDict({sorted_normal_dict})"
        assert repr(self.sorted_dict_items) == f"SortedDictItems({sorted_normal_dict_items_list})"
        assert repr(self.sorted_dict_keys) == f"SortedDictKeys({sorted_normal_dict_keys_list})"
        assert repr(self.sorted_dict_values) == f"SortedDictValues({sorted_normal_dict_values_list})"

        sorted_normal_dict_len = len(sorted_normal_dict)
        assert len(self.sorted_dict) == sorted_normal_dict_len
        assert len(self.sorted_dict_items) == sorted_normal_dict_len
        assert len(self.sorted_dict_keys) == sorted_normal_dict_len
        assert len(self.sorted_dict_values) == sorted_normal_dict_len

        assert [*self.sorted_dict] == sorted_normal_dict_keys_list
        assert [*reversed(self.sorted_dict)] == sorted_normal_dict_keys_list[::-1]
        assert [*self.sorted_dict_items] == sorted_normal_dict_items_list
        assert [*reversed(self.sorted_dict_items)] == sorted_normal_dict_items_list[::-1]
        assert [*self.sorted_dict_keys] == sorted_normal_dict_keys_list
        assert [*reversed(self.sorted_dict_keys)] == sorted_normal_dict_keys_list[::-1]
        assert [*self.sorted_dict_values] == sorted_normal_dict_values_list
        assert [*reversed(self.sorted_dict_values)] == sorted_normal_dict_values_list[::-1]

        assert self.sorted_dict.key_type is self.key_type

        # It is useful to have a list of the keys. Instead of updating it
        # constantly, just do it here.
        self.sorted_keys[:] = [*sorted_normal_dict]

        # Prevent inactive iterators from being finalised by holding references
        # to them. This serves to check whether they release their locks before
        # finalisation.
        active_iterators = []
        for iterator in self.active_iterators:
            if iterator.active:
                active_iterators.append(iterator)
            else:
                self.inactive_iterators.append(iterator)
        self.active_iterators = active_iterators

    ###########################################################################
    # `contains` for the sorted dictionary and its keys.
    ###########################################################################

    @precondition(prec_key_type_not_set)
    @rule(instance=rule_sorted_dict_or_sorted_dict_keys(), key=all_keys)
    def contains_key_type_not_set(self, instance, key):
        with pytest.raises(RuntimeError, match="key type not set: insert at least one item first"):
            _ = key in instance

    @precondition(prec_key_type_set)
    @rule(instance=rule_sorted_dict_or_sorted_dict_keys(), key=rule_key_wrong_type())
    def contains_wrong_type(self, instance, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            _ = key in instance

    @precondition(prec_key_type_admits_nan)
    @rule(instance=rule_sorted_dict_or_sorted_dict_keys(), key=rule_key_is_nan())
    def contains_nan(self, instance, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            _ = key in instance

    @precondition(prec_key_type_set)
    @rule(instance=rule_sorted_dict_or_sorted_dict_keys(), key=rule_key_right_type())
    def contains_probably_false(self, instance, key):
        assert (key in instance) == (key in self.normal_dict)

    @precondition(prec_keys_not_empty)
    @rule(instance=rule_sorted_dict_or_sorted_dict_keys(), key=rule_key_exists())
    def contains_true(self, instance, key):
        assert key in instance

    ###########################################################################
    # `contains` for the sorted dictionary items.
    ###########################################################################

    @rule()
    def contains2_wrong_call(self):
        assert [object, object, object] not in self.sorted_dict_items
        assert (object, object, object) not in self.sorted_dict_items

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type(), value=st.integers())
    def contains2_wrong_type(self, key, value):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            _ = (key, value) in self.sorted_dict_items

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type(), value=st.integers())
    def contains2_probably_false_because_of_key(self, key, value):
        assert ((key, value) in self.sorted_dict_items) == ((key, value) in self.normal_dict.items())

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists(), value=st.integers())
    def contains2_probably_false_because_of_value(self, key, value):
        assert ((key, value) in self.sorted_dict_items) == ((key, value) in self.normal_dict.items())

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists())
    def contains2_true(self, key):
        assert (key, self.normal_dict[key]) in self.sorted_dict_items

    ###########################################################################
    # `ior`.
    ###########################################################################

    @rule()
    def ior_not_iterable(self):
        with pytest.raises(TypeError, match="object is not iterable"):
            self.sorted_dict |= None

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported(), bad_other=rule_items_unsupported())
    def ior_items_wrong_type_empty(self, good_other, bad_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict |= [*good_other, *bad_other]

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def ior(self, good_other):
        self.normal_dict |= good_other
        self.sorted_dict |= good_other

    ###########################################################################
    # `getitem` for the sorted dictionary.
    ###########################################################################

    @precondition(prec_key_type_not_set)
    @rule(key=all_keys)
    def getitem_key_type_not_set(self, key):
        with pytest.raises(RuntimeError, match="key type not set: insert at least one item first"):
            self.sorted_dict[key]

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def getitem_wrong_type(self, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict[key]

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def getitem_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict[key]

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type())
    def getitem_probably_key_error(self, key):
        if key not in self.normal_dict:
            with pytest.raises(KeyError, match=re.escape(f"{key!r}")):
                self.sorted_dict[key]
        else:
            assert self.sorted_dict[key] == self.normal_dict[key]

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists())
    def getitem(self, key):
        assert self.sorted_dict[key] == self.normal_dict[key]

    ###########################################################################
    # `getitem` for the sorted dictionary items, keys and values.
    ###########################################################################

    @rule(instance=rule_sorted_dict_items_or_keys_or_values())
    def getitem2_wrong_call(self, instance):
        idx = 0.0
        with pytest.raises(
            TypeError,
            match=re.escape(
                f"got index {idx} of type {type(idx)}, want index of type <class 'int'> or <class 'slice'>"
            ),
        ):
            instance[idx]

    @rule(instance=rule_sorted_dict_items_or_keys_or_values())
    def getitem2_index_error_cannot_convert(self, instance):
        with pytest.raises(IndexError, match="cannot fit 'int' into an index-sized integer"):
            instance[sys.maxsize + 1]

    @rule(instance=rule_sorted_dict_items_or_keys_or_values(), idx=rule_invalid_position())
    def getitem2_index_error_out_of_range(self, instance, idx):
        with pytest.raises(IndexError, match=f"got invalid index {idx} for view of length {len(self.normal_dict)}"):
            instance[idx]

    @precondition(prec_keys_not_empty)
    @rule(instance=rule_sorted_dict_items_or_keys_or_values(), idx=rule_valid_position())
    def getitem2_position(self, instance, idx):
        observed = instance[idx]
        expected = self.key_to_item_or_key_or_value(self.sorted_keys[idx], instance)
        assert observed == expected

    @rule(instance=rule_sorted_dict_items_or_keys_or_values(), idx=rule_valid_slice())
    def getitem2_slice(self, instance, idx):
        observed = instance[idx]
        expected = [self.key_to_item_or_key_or_value(key, instance) for key in self.sorted_keys[idx]]
        assert observed == expected

    ###########################################################################
    # `setitem`.
    ###########################################################################

    @precondition(prec_key_type_not_set)
    @rule(key=unsupported_keys)
    def setitem_key_unsupported(self, key):
        with pytest.raises(TypeError, match=re.escape(f"got key {key!r} of unsupported type {type(key)}")):
            self.sorted_dict[key] = None

    @precondition(prec_key_type_not_set)
    @rule(key=rule_key_is_nan())
    def setitem_nan_empty(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict[key] = None

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def setitem_wrong_type(self, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict[key] = None

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def setitem_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict[key] = None

    @precondition(prec_key_type_not_set)
    @rule(key=supported_keys, value=st.integers())
    def setitem_empty(self, key, value):
        self.key_type = type(key)
        self.normal_dict[key] = value
        self.sorted_dict[key] = value

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type(), value=st.integers())
    def setitem_probably_new(self, key, value):
        self.normal_dict[key] = value
        self.sorted_dict[key] = value

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists(), value=st.integers())
    def setitem_existing(self, key, value):
        self.normal_dict[key] = value
        self.sorted_dict[key] = value

    ###########################################################################
    # `delitem`.
    ###########################################################################

    @precondition(prec_key_type_not_set)
    @rule(key=all_keys)
    def delitem_key_type_not_set(self, key):
        with pytest.raises(RuntimeError, match="key type not set: insert at least one item first"):
            del self.sorted_dict[key]

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def delitem_wrong_type(self, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            del self.sorted_dict[key]

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def delitem_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            del self.sorted_dict[key]

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type())
    def delitem_probably_key_error(self, key):
        if key not in self.normal_dict:
            with pytest.raises(KeyError, match=re.escape(f"{key!r}")):
                del self.sorted_dict[key]

    @precondition(prec_active_iterators_locked_some_keys)
    @rule(key=rule_locked_key())
    def delitem_runtime_error(self, key):
        with pytest.raises(
            RuntimeError, match=r"operation not permitted: key-value pair locked by [\d]+ iterator\(s\)"
        ):
            del self.sorted_dict[key]

    @precondition(prec_active_iterators_locked_not_all_keys)
    @rule(key=rule_unlocked_key())
    def delitem(self, key):
        del self.normal_dict[key]
        del self.sorted_dict[key]

    ###########################################################################
    # `iter`.
    ###########################################################################

    @rule(instance=rule_sorted_dict_or_sorted_dict_items_or_keys_or_values())
    def iter(self, instance):
        self.active_iterators.append(IteratorWrapper(iter(instance), fwd=True, sorted_keys=self.sorted_keys))

    ###########################################################################
    # `reversed`.
    ###########################################################################

    @rule(instance=rule_sorted_dict_or_sorted_dict_items_or_keys_or_values())
    def reversed(self, instance):
        self.active_iterators.append(IteratorWrapper(reversed(instance), fwd=False, sorted_keys=self.sorted_keys))

    ###########################################################################
    # `next`.
    ###########################################################################

    @precondition(prec_keys_not_empty)
    @precondition(prec_active_iterators_not_empty)
    @rule(iterator=rule_active_iterator())
    def next_active(self, iterator):
        next_key, observed = iterator.next()
        if next_key is None:
            with pytest.raises(StopIteration):
                next(iterator.iterator)
        else:
            expected = self.key_to_item_or_key_or_value(next_key, iterator.iterator)
            assert observed == expected

    @precondition(prec_inactive_iterators_not_empty)
    @rule(iterator=rule_inactive_iterator())
    def next_inactive(self, iterator):
        with pytest.raises(StopIteration):
            next(iterator.iterator)

    ###########################################################################
    # `clear`.
    ###########################################################################

    @precondition(prec_active_iterators_not_empty)
    @rule()
    def clear_runtime_error(self):
        with pytest.raises(
            RuntimeError, match=r"operation not permitted: sorted dictionary locked by [\d]+ iterator\(s\)"
        ):
            self.sorted_dict.clear()

    @precondition(prec_active_iterators_empty)
    @rule()
    def clear(self):
        self.normal_dict.clear()
        self.sorted_dict.clear()
        self.active_iterators.clear()
        self.inactive_iterators.clear()

    ###########################################################################
    # `copy`.
    ###########################################################################

    @rule()
    def copy(self):
        self.sorted_dict = self.sorted_dict.copy()
        self.sorted_dict_items = self.sorted_dict.items()
        self.sorted_dict_keys = self.sorted_dict.keys()
        self.sorted_dict_values = self.sorted_dict.values()
        self.active_iterators.clear()
        self.inactive_iterators.clear()

    ###########################################################################
    # `get`.
    ###########################################################################

    @rule(args=st.sampled_from([(), (object, object, object)]))
    def get_wrong_call(self, args):
        with pytest.raises(TypeError, match=re.escape(f"get() takes 1 to 2 positional arguments ({len(args)} given)")):
            self.sorted_dict.get(*args)

    @precondition(prec_key_type_not_set)
    @rule(key=all_keys)
    def get_key_type_not_set(self, key):
        with pytest.raises(RuntimeError, match="key type not set: insert at least one item first"):
            self.sorted_dict.get(key)

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def get_wrong_type(self, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.get(key)

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def get_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.get(key)

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type(), value=st.integers())
    def get_probably_something(self, key, value):
        assert self.sorted_dict.get(key) == self.normal_dict.get(key)
        assert self.sorted_dict.get(key, value) == self.normal_dict.get(key, value)

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists(), value=st.integers())
    def get_existing(self, key, value):
        assert self.sorted_dict.get(key) == self.normal_dict.get(key)
        assert self.sorted_dict.get(key, value) == self.normal_dict.get(key, value)

    ###########################################################################
    # `setdefault`.
    ###########################################################################

    @rule(args=st.sampled_from([(), (object, object, object)]))
    def setdefault_wrong_call(self, args):
        with pytest.raises(
            TypeError, match=re.escape(f"setdefault() takes 1 to 2 positional arguments ({len(args)} given)")
        ):
            self.sorted_dict.setdefault(*args)

    @precondition(prec_key_type_not_set)
    @rule(key=all_keys)
    def setdefault_key_type_not_set(self, key):
        with pytest.raises(RuntimeError, match="key type not set: insert at least one item first"):
            self.sorted_dict.setdefault(key)

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def setdefault_wrong_type(self, key):
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.setdefault(key)

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def setdefault_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.setdefault(key)

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type())
    def setdefault_probably_new(self, key):
        assert self.sorted_dict.setdefault(key) == self.normal_dict.setdefault(key)

    @precondition(prec_key_type_set)
    @rule(key=rule_key_right_type(), value=st.integers())
    def setdefault_probably_new_default(self, key, value):
        assert self.sorted_dict.setdefault(key, value) == self.normal_dict.setdefault(key, value)

    @precondition(prec_keys_not_empty)
    @rule(key=rule_key_exists())
    def setdefault_existing(self, key):
        assert self.sorted_dict.setdefault(key) == self.normal_dict.setdefault(key)

    ###########################################################################
    # `update` without changes.
    ###########################################################################

    @rule()
    def update_empty_dict(self):
        self.sorted_dict.update({})

    @rule(other=st.sampled_from(([], set(), ())))
    def update_empty_sequence(self, other):
        self.sorted_dict.update(other)

    @rule()
    def update_nothing(self):
        self.sorted_dict.update()

    @rule()
    def update_kwargs(self):
        # This currently does nothing.
        self.sorted_dict.update(abc="def")

    @rule()
    def update_wrong_call(self):
        with pytest.raises(TypeError, match=re.escape("update() takes 0 to 1 positional arguments (2 given)")):
            self.sorted_dict.update(None, None)

    ###########################################################################
    # `update` with a dictionary.
    ###########################################################################

    @rule()
    def update_not_iterable(self):
        bad_other = type("NotDict", (), {"keys": None})()
        with pytest.raises(TypeError, match="object is not iterable"):
            self.sorted_dict.update(bad_other)

    @precondition(prec_key_type_not_set)
    @rule(bad_other=rule_items_unsupported())
    def update_unsupported_empty(self, bad_other):
        key = bad_other[0][0]
        with pytest.raises(TypeError, match=re.escape(f"got key {key!r} of unsupported type {type(key)}")):
            self.sorted_dict.update(dict(bad_other))

    @precondition(prec_key_type_not_set)
    @rule(key=rule_key_is_nan())
    def update_nan_empty(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update({key: 0})

    @precondition(prec_key_type_not_set)
    @rule()
    def update_getitem_error_empty(self):
        bad_other = type("NotDict", (), {"__iter__": lambda *_: (i for i in range(10)), "keys": None})()
        with pytest.raises(TypeError, match="object is not subscriptable"):
            self.sorted_dict.update(bad_other)

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported(), bad_other=rule_items_unsupported())
    def update_items_wrong_type_empty(self, good_other, bad_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update(dict([*good_other, *bad_other]))

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_float())
    def update_nan_after_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        key = self.key_type("nan")
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update(dict([*good_other, (key, 0)]))

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported())
    def update_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        self.sorted_dict.update(dict(good_other))

    @precondition(prec_key_type_set)
    @rule(bad_other=rule_items_wrong_type())
    def update_unsupported(self, bad_other):
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update(dict(bad_other))

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def update_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update({key: 0})

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type(), bad_other=rule_items_unsupported())
    def update_items_unsupported_after(self, good_other, bad_other):
        self.normal_dict.update(good_other)
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update(dict([*good_other, *bad_other]))

    @precondition(prec_key_type_admits_nan)
    @rule(good_other=rule_items_right_type(), key=rule_key_is_nan())
    def update_nan_after(self, good_other, key):
        self.normal_dict.update(good_other)
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update(dict([*good_other, (key, 0)]))

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def update(self, good_other):
        self.normal_dict.update(good_other)
        self.sorted_dict.update(dict(good_other))

    ###########################################################################
    # `update` with an iterable.
    ###########################################################################

    @rule()
    def update2_not_iterable(self):
        with pytest.raises(TypeError, match="object is not iterable"):
            self.sorted_dict.update(None)

    @precondition(prec_key_type_not_set)
    @rule(bad_other=rule_items_unsupported())
    def update2_unsupported_empty(self, bad_other):
        key = bad_other[0][0]
        with pytest.raises(TypeError, match=re.escape(f"got key {key!r} of unsupported type {type(key)}")):
            self.sorted_dict.update(bad_other)

    @precondition(prec_key_type_not_set)
    @rule(key=rule_key_is_nan())
    def update2_nan_empty(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update([(key, 0)])

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported())
    def update2_not_unpackable_after_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        with pytest.raises(TypeError, match="got non-sequence element, want all elements to be sequences"):
            self.sorted_dict.update([*good_other, None])

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported())
    def update2_unpack_into_too_few_after_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        with pytest.raises(
            ValueError, match=f"got sequence of length 0 at position {len(good_other)}, want sequence of length 2"
        ):
            self.sorted_dict.update([*good_other, ()])

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported(), bad_other=rule_items_unsupported())
    def update2_items_wrong_type_empty(self, good_other, bad_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update([*good_other, *bad_other])

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_float())
    def update2_nan_after_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        key = self.key_type("nan")
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update([*good_other, (key, 0)])

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported())
    def update2_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        self.sorted_dict.update(good_other)

    @precondition(prec_key_type_set)
    @rule(bad_other=rule_items_wrong_type())
    def update2_unsupported(self, bad_other):
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update(bad_other)

    @precondition(prec_key_type_admits_nan)
    @rule(key=rule_key_is_nan())
    def update2_nan(self, key):
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update([(key, 0)])

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def update2_not_unpackable_after(self, good_other):
        self.normal_dict.update(good_other)
        with pytest.raises(TypeError, match="got non-sequence element, want all elements to be sequences"):
            self.sorted_dict.update([*good_other, None])

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def update2_unpack_into_too_few_after(self, good_other):
        self.normal_dict.update(good_other)
        with pytest.raises(
            ValueError, match=f"got sequence of length 0 at position {len(good_other)}, want sequence of length 2"
        ):
            self.sorted_dict.update([*good_other, ()])

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type(), bad_other=rule_items_unsupported())
    def update2_items_unsupported_after(self, good_other, bad_other):
        self.normal_dict.update(good_other)
        key = bad_other[0][0]
        with pytest.raises(
            TypeError, match=re.escape(f"got key {key!r} of type {type(key)}, want key of type {self.key_type}")
        ):
            self.sorted_dict.update([*good_other, *bad_other])

    @precondition(prec_key_type_admits_nan)
    @rule(good_other=rule_items_right_type(), key=rule_key_is_nan())
    def update2_nan_after(self, good_other, key):
        self.normal_dict.update(good_other)
        with pytest.raises(ValueError, match=re.escape(f"got bad key {key!r} of type {type(key)}")):
            self.sorted_dict.update([*good_other, (key, 0)])

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def update2(self, good_other):
        self.normal_dict.update(good_other)
        self.sorted_dict.update(good_other)

    ###########################################################################
    # `update` with a sorted dictionary.
    ###########################################################################

    @precondition(prec_key_type_set)
    @rule(key=rule_key_wrong_type())
    def update3_wrong_type(self, key):
        with pytest.raises(
            ValueError,
            match=re.escape(
                f"got sorted dictionary with key type {type(key)}, want sorted dictionary with key type {self.key_type}"
            ),
        ):
            self.sorted_dict.update(SortedDict({key: None}))

    @precondition(prec_key_type_not_set)
    @rule(good_other=rule_items_supported())
    def update3_empty(self, good_other):
        self.key_type = type(good_other[0][0])
        self.normal_dict.update(good_other)
        self.sorted_dict.update(SortedDict(good_other))

    @precondition(prec_key_type_not_set)
    @rule()
    def update3_empty_nothing(self):
        self.sorted_dict.update(SortedDict())

    @precondition(prec_key_type_set)
    @rule()
    def update3_nothing(self):
        self.sorted_dict.update(SortedDict())

    @precondition(prec_key_type_set)
    @rule(good_other=rule_items_right_type())
    def update3(self, good_other):
        self.sorted_dict.update(SortedDict(good_other))
        self.normal_dict.update(good_other)

    ###########################################################################
    # `key_type`.
    ###########################################################################

    @precondition(prec_key_type_not_set)
    @rule(key_type=unsupported_key_types)
    def set_key_type_unsupported(self, key_type):
        with pytest.raises(ValueError, match=f"got {key_type}, want a supported key type"):
            self.sorted_dict.key_type = key_type

    @precondition(prec_key_type_set)
    @rule(key_type=rule_key_type_wrong())
    def set_key_type_wrong(self, key_type):
        with pytest.raises(AttributeError, match=f"cannot change key type from {self.key_type} to {key_type}"):
            self.sorted_dict.key_type = key_type

    @precondition(prec_key_type_not_set)
    @rule(key_type=supported_key_types)
    def set_key_type_when_not_set(self, key_type):
        self.key_type = self.sorted_dict.key_type = key_type

    @precondition(prec_key_type_set)
    @rule()
    def set_key_type_same(self):
        self.sorted_dict.key_type = self.key_type

    @rule()
    def del_key_type(self):
        with pytest.raises(AttributeError, match="cannot delete attribute"):
            del self.sorted_dict.key_type

    ###########################################################################
    # `init`.
    ###########################################################################

    @rule()
    def init_wrong_call(self):
        with pytest.raises(TypeError, match=re.escape("SortedDict() takes 0 to 1 positional arguments (2 given)")):
            SortedDict(object, object)

    @rule()
    def init_not_iterable(self):
        with pytest.raises(TypeError, match="object is not iterable"):
            SortedDict(object)

    @rule()
    def init_empty(self):
        self.reinitialise([])

    @rule(good_other=rule_items_supported())
    def init(self, good_other):
        self.reinitialise(good_other)


TestFuzz = FuzzMachine.TestCase
