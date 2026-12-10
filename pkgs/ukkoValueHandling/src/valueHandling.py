from copy import deepcopy
from dataclasses import dataclass
import sys
from typing import Any, Literal, Tuple, Union


from ukkoUtils import asJsonStr, asJsonRStr
from appLogging import appLog
import escapeFormatting

################################################################################


class ValueLimitations:
    def __init__(
        self,
        kind: str | None = None,
        minValue: float | None = None,
        maxValue: float | None = None,
    ):
        ####
        # Normalise kind
        self.kind: str | None = (
            None
            if kind is None
            else {"UINT16": "u16", "INT16": "s16", "FLOAT32": "float"}.get(kind, kind)
        )

        ########
        #
        self.minValue: float | None = minValue
        self.maxValue: float | None = maxValue
        self._errors = []
        if not self._recalc():
            self._appendError(f"Unable to create {self.asJsonable()}")

    @property
    def hasLimits(self) -> bool:
        return self.minValue is not None or self.maxValue is not None

    def asText_withDefault(self, defaultValue: Any | None = None) -> str:

        myKindRange = ValueLimitations.kind_numericInfo(self.kind)
        if myKindRange == (self.minValue, self.maxValue):
            result = self.kind or "Unknown"
        elif self.minValue is None and self.maxValue is None:
            result = "Any" if not self.kind else self.kind
        else:
            result = f"{self.kind if self.kind not in ['float',None] else ''}"

        defaultValueTxt = (
            None
            if defaultValue is None
            else escapeFormatting.escapeIfNeeded(str(defaultValue))
        )

        if self.minValue is not None and self.maxValue is not None:
            if self.minValue != self.maxValue:
                if self.minValue == defaultValue:
                    defaultValueTxt = None
                    minSuffix = "^"
                else:
                    minSuffix = ""
                if self.maxValue == defaultValue:
                    defaultValueTxt = None
                    maxSuffix = "^"
                else:
                    maxSuffix = ""

                result += f" [{minSuffix}{self.minValue}…{self.maxValue}{maxSuffix}]"
            elif defaultValue is None:
                result += f" [⚠️  Forced {self.minValue}]"
            elif self.minValue != defaultValue:
                result += f" [⚠️  Locked {self.minValue}]"
            else:
                result += f" [Locked {defaultValueTxt}]"
                defaultValueTxt = None
        elif self.minValue is not None:
            result += f" ≥ {self.minValue}"
        elif self.maxValue is not None:
            result += f" ≤ {self.maxValue}"

        if defaultValueTxt is not None:
            result += f" (Default {defaultValueTxt})"

        return result.strip()

    def asJsonable(self, defaultValue: Any | None = None) -> dict[str, Any] | str:
        obj: dict[str, Any] = {}

        if not self._errors:
            return self.asText_withDefault(defaultValue)
        else:
            obj["asText"] = self.asText_withDefault(defaultValue)
            if self.kind is not None:
                obj["kind"] = self.kind
            if self.minValue is not None:
                obj["minValue"] = self.minValue
            if self.maxValue is not None:
                obj["maxValue"] = self.maxValue
            if self._errors:
                obj["errors"] = self._errors
            return obj

    def doValidateValue(self, value: Any) -> Tuple[str | None, Any]:
        """Returns (errorMsg, refinedValue)"""

        def returnFailure(msg: str) -> Tuple[str, Any]:
            return (
                f"{asJsonStr(value)} is {msg}. Valid: {self.asText_withDefault()}",
                value,
            )

        if self.kind == "float":
            try:
                valueOut = float(value)
            except Exception:
                return returnFailure("not numeric")
        elif self.kind == "bool":
            if isinstance(value, bool):
                return None, value
            elif isinstance(value, (int, float)) and value in (0, 1):
                return None, bool(value)
            elif isinstance(value, str) and value.lower() in ("true", "false"):
                return None, (value.lower() == "true")
            else:
                return returnFailure("not boolean (0,1,true,false)")
        elif self.isNumeric():
            try:
                valueOut = int(value)
            except Exception:
                return returnFailure("not an integer")
        elif self.kind:
            return returnFailure(f"not a recognized type `{self.kind}`")
        else:
            return None, value
        #
        # Now 'valueOut' is numeric, and we can check the range
        #
        if self.minValue is not None and valueOut < self.minValue:
            return returnFailure(f"less than minimum {self.minValue}")
        if self.maxValue is not None and valueOut > self.maxValue:
            return returnFailure(f"greater than maximum {self.maxValue}")
        # @todo: Add validation of time_ns and time_n|immediate types

        return None, valueOut

    def isNumeric(self) -> bool:
        return self.kind in ValueLimitations.NUMERIC_RANGES

    def merge(self, other: "ValueLimitations"):
        self._limitRange(other.minValue, other.maxValue)

        _otherRange = ValueLimitations.kind_numericInfo(other.kind)
        if _otherRange:
            self._limitRange(_otherRange[0], _otherRange[1])

        #####################
        # Merge Kinds
        if other.kind and (self.kind != other.kind):
            if not self.kind:
                self.kind = other.kind

        if not self._recalc():
            self._appendError(f"Unable to merge: {other} -> {self}")

    def _recalc(self) -> bool:
        _numericRange = ValueLimitations.kind_numericInfo(self.kind)
        if _numericRange is None:
            return True

        self._limitRange(_numericRange[0], _numericRange[1])
        _newKind = ValueLimitations.kind_getSmallestEnclosingRange(
            self.minValue, self.maxValue
        )
        if _newKind is None:
            return False
        self.kind = _newKind
        return True

    ##################
    #
    def _appendError(self, msg: str):
        if msg and not msg in self._errors:
            self._errors.append(msg)

    @staticmethod
    def kind_getSmallestEnclosingRange(min: Any | None, max: Any | None) -> str | None:
        if min is None and max is None:
            return None

        for kind, (kindMin, kindMax) in ValueLimitations.NUMERIC_RANGES.items():
            if (min is None or min >= kindMin) and (max is None or max <= kindMax):
                return kind

        return None

    #######################################################
    # This smallest to largest
    #
    NUMERIC_RANGES = {
        "bool": (0, 1),
        "u8": (0, 2**8 - 1),
        "s8": (-(2**7), 2**7 - 1),
        "u16": (0, 2**16 - 1),
        "s16": (-(2**15), 2**15 - 1),
        "u32": (0, 2**32 - 1),
        "s32": (-(2**31), 2**31 - 1),
        "timestamp_ns": (1, 2**64 - 2),
        "timestamp_ns|immediate": (0, 2**64 - 2),
        "u64": (0, 2**64 - 1),
        "s64": (-(2**63), 2**63 - 1),
        "uint": (0, 2**64 - 1),
        "int": (-(2**63), 2**63 - 1),
        "float": (float("-inf"), float("inf")),
        "UINT8": (0, 2**8 - 1),
        "INT8": (-(2**7), 2**7 - 1),
        "UINT16": (0, 2**16 - 1),
        "INT16": (-(2**15), 2**15 - 1),
        "UINT32": (0, 2**32 - 1),
        "INT32": (-(2**31), 2**31 - 1),
        "UINT64": (0, 2**64 - 1),
        "INT64": (-(2**63), 2**63 - 1),
    }

    @staticmethod
    def kind_numericInfo(kind: str | None) -> Tuple[float, float] | None:
        return (
            ValueLimitations.NUMERIC_RANGES[kind]
            if kind and kind in ValueLimitations.NUMERIC_RANGES
            else None
        )

    def _limitRange(self, otherMin: float | None, otherMax: float | None):
        if otherMin is not None:
            if self.minValue is None or otherMin > self.minValue:
                self.minValue = otherMin
        if otherMax is not None:
            if self.maxValue is None or otherMax < self.maxValue:
                self.maxValue = otherMax


class ValueSourceList:
    def __init__(self, _src: None | list[str] = None):
        self.srcs = _src or list[str]()

    @property
    def isEmpty(self) -> bool:
        return len(self.srcs) == 0

    @property
    def flatName(self) -> str:
        return ".".join([x for x in self.srcs if ((x != "") and not x.endswith("<"))])

    def getObjectAndElementName(self, topObject: Any) -> tuple[Any, str]:
        """Returns (parentObj, fieldName)"""
        parentObj = topObject
        if len(self.srcs) == 0:
            nameOut = ""
        else:
            nameOut = self.srcs[-1]

            for _name in self.srcs[:-1]:
                if parentObj is not None:
                    parentObj = getattr(parentObj, self.sanitiseFieldName(_name), None)

        return parentObj, self.sanitiseFieldName(nameOut)

    def asJsonable(
        self, style: Literal["text", "full", "simple"] = "full"
    ) -> str | dict[str, Any]:
        if style == "text":
            result = self.flatName
            location = self.getLocation(result)
            if location is not None:
                result += "=" + location
            if self.isHidden:
                result = "!" + result
            return result
        else:
            result = dict[str, Any]()

            if style == "full":
                result["name"] = self.flatName
                result["location"] = self.getLocation()
            else:
                location = self.getLocation(self.flatName)
                if location is not None:
                    result["location"] = location

            return result

    @property
    def location(self) -> str:
        return ".".join(self.locationList)

    def getLocation(self, unlessThis: str | None = None) -> str | None:
        _location = self.location
        return None if (_location == unlessThis) else _location

    @property
    def isHidden(self) -> bool:
        return any(
            (x.startswith("_") or x.endswith("_locked")) and not x.endswith("<")
            for x in self.srcs
        )  # ("._" in ("."+self.name)) or self.name.endswith("_locked")

    @staticmethod
    def sanitiseFieldName(name: str) -> str:
        """Remove the suffix '<' from a field name, if it has one. The suffix is used in the spec to indicate that the field should collapse - the names get shifted up one."""
        return name.removesuffix("<")

    @property
    def locationList(self) -> tuple[str, ...]:
        return tuple([self.sanitiseFieldName(x) for x in self.srcs])


class ValueSpec:
    def __init__(
        self,
        limitations: ValueLimitations | None = None,
        defaultValue: Any | None = None,
        namedElements: "dict[str,ValueSpec] | None" = None,
    ):
        #        self.srcList=list[str]()
        self.limitations: ValueLimitations | None = limitations
        self.defaultValue: Any | None = defaultValue
        self.namedElements: dict[str, ValueSpec] = namedElements or {}

    @property
    def containsNonEmptyElements(self) -> bool:
        return False if self.namedElements is None else len(self.namedElements) > 0
        return len(self.flatElements()) > 0

    def asPrettyText(self) -> str:

        _limitations = self.limitations

        result = ""
        if _limitations is not None:
            result += f"{_limitations.asText_withDefault(self.defaultValue)}"
        return result

    def asJsonable(self):
        obj: str | dict[str, Any] = {}

        if self.namedElements is not None:
            if self.limitations is not None and self.defaultValue is None:
                _typeText = self.limitations.asJsonable()
                if not isinstance(_typeText, str):
                    _typeText = asJsonStr(_typeText)
                obj[_typeText] = {
                    _name: _value.asJsonable()
                    for _name, _value in self.namedElements.items()
                }
            else:
                if self.limitations is not None:
                    obj["type"] = self.limitations.asJsonable()
                if self.defaultValue is not None:
                    obj["default"] = self.defaultValue
                if self.namedElements:
                    obj["namedElements"] = {
                        _name: _value.asJsonable()
                        for _name, _value in self.namedElements.items()
                    }

        elif False and self.limitations is not None and self.defaultValue is not None:
            obj = f"{self.limitations.asJsonable(self.defaultValue)}, default={self.defaultValue}"
            if self.srcList:
                obj += f"(srcList: {'.'.join(self.srcList)})"
        else:
            if self.limitations is not None:
                obj["limitations"] = self.limitations.asJsonable()
            if self.defaultValue is not None:
                obj["defaultValue"] = self.defaultValue
        return obj

    def asFlatList(
        self, _srcList: ValueSourceList | None = None, withExtraLogging: bool = False
    ) -> list["SourcedSpec"]:
        result = list[SourcedSpec]()

        srcList: ValueSourceList = _srcList or ValueSourceList()

        if self.namedElements:
            for _name, _value in self.namedElements.items():
                newSrcList = ValueSourceList(srcList.srcs + [_name])
                if _name.startswith("_"):
                    result.extend(
                        _value.asFlatList(newSrcList, withExtraLogging=withExtraLogging)
                    )
                else:
                    result.append(SourcedSpec(newSrcList, _value))
        return result

    def merge(self, other: "ValueSpec"):
        if self.limitations is None:
            self.limitations = deepcopy(other.limitations)
        elif other.limitations is not None:
            self.limitations.merge(other.limitations)

        if self.defaultValue is None:
            self.defaultValue = deepcopy(other.defaultValue)
        elif other.defaultValue is not None and self.defaultValue != other.defaultValue:
            appLog.print_warning(
                f"Unable to merge default values: {self.defaultValue} <- {other.defaultValue}"
            )

        if self.namedElements is None:
            self.namedElements = other.namedElements
        elif other.namedElements is not None:
            self.namedElements.update(
                other.namedElements
            )  # @todo: Note if collision occurs


@dataclass
class SourcedSpec:
    srcList: ValueSourceList
    spec: ValueSpec

    def asJsonable(self, skipName: bool = False) -> dict[str, Any]:
        result = dict[str, Any]()
        extras = self.srcList.asJsonable("simple" if skipName else "full")
        if extras and isinstance(extras, dict):
            result.update(extras)
        result["spec"] = self.spec.asJsonable()
        return result

    def asPretty(self, skipName: bool = False) -> str:
        result = dict[str, Any]()
        extras = self.srcList.asJsonable("simple" if skipName else "full")
        if extras and isinstance(extras, dict):
            result.update(extras)

        return self.spec.asPrettyText() + " @" + self.srcList.location

    def getObjectAndElementName(self, topObject: Any) -> tuple[Any, str]:
        return self.srcList.getObjectAndElementName(topObject)

    def merge(self, other: "SourcedSpec"):
        if self.srcList.isEmpty:
            self.srcList = other.srcList
        elif self.srcList != other.srcList:
            raise ValueError(
                f"Sources not matching: Merging {other.srcList.asJsonable()} to {self.srcList.asJsonable()}"
            )
        self.spec.merge(other.spec)

    @property
    def isHidden(self) -> bool:
        return self.srcList.isHidden

    @property
    def flatName(self) -> str:
        return self.srcList.flatName

    @property
    def limitations(self) -> ValueLimitations | None:
        return self.spec.limitations


class SourcedSpecWithUsage:
    def __init__(self, value: Any, usages: list[str] | None = None):
        self.value = value
        self._usages = usages or []
        self.spec = SourcedSpec(ValueSourceList(), ValueSpec())

    def asJsonable(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "usages": self._usages,
            "spec": self.spec.asJsonable(),
        }

    def noteUsage(self, usage: str):
        if usage not in self._usages:
            self._usages.append(usage)

    @staticmethod
    def getValue(src: Union["SourcedSpecWithUsage", None]) -> Any:
        if src is None:
            return None
        else:
            return src.value


class GroupOfSourcedSpecs(dict[str, SourcedSpec]):

    @classmethod
    def createFrom_ValueSpecDict(
        cls,
        src: dict[str, ValueSpec] | None,
        includeHidden: bool = True,
        withExtraLogging: bool = False,
    ) -> "GroupOfSourcedSpecs":

        flatList = list[SourcedSpec]()

        if src is not None:
            for _name, _value in src.items():
                flatList.extend(
                    _value.asFlatList(
                        ValueSourceList([_name]), withExtraLogging=withExtraLogging
                    )
                )

        return GroupOfSourcedSpecs(
            {x.flatName: x for x in flatList if (not x.isHidden) or includeHidden}
        )

    def asJsonable(self):
        outObj = {}
        for name, value in self.items():
            if isinstance(value, SourcedSpec):
                outObj[name] = value.asJsonable()
            else:
                outObj[name] = "???"

        return outObj

    def merge(self, other: "GroupOfSourcedSpecs"):
        for value in other.values():
            self.appendEntry(value)

    def appendEntry(self, value: SourcedSpec):
        name = value.flatName
        if name not in self:
            self[name] = deepcopy(value)
        elif asJsonStr(self[name]) != asJsonStr(value):
            appLog.print_warning(
                f"Duplicate SourcedSpec for '{name}': {asJsonStr(self[name])} <- {asJsonStr(value)}"
            )

    def asFlatList(self, withExtraLogging: bool = False) -> list[SourcedSpec]:
        result = list[SourcedSpec]()
        for _name, _value in self.items():
            result.extend(
                _value.spec.asFlatList(
                    ValueSourceList([_name]), withExtraLogging=withExtraLogging
                )
            )
        return result

    def asFlattened(
        self, includeHidden: bool = False, withExtraLogging: bool = False
    ) -> "GroupOfSourcedSpecs":
        result = GroupOfSourcedSpecs()

        flatList = self.asFlatList(withExtraLogging=withExtraLogging)

        for x in flatList:
            if includeHidden or not x.isHidden:
                result[x.flatName] = x
        return result


def parseNamedParams_orErrMsg(paramsTxt: str) -> dict[str, Any] | str:

    if (paramsTxt != "") and (not paramsTxt.startswith("{")):
        paramsTxt = "{" + paramsTxt + "}"

    if paramsTxt == "":
        return {}

    try:
        import json5

        params = json5.loads(paramsTxt)
        if isinstance(params, dict) and all(isinstance(k, str) for k in params.keys()):
            return params
        return f"Parsed `{paramsTxt}` as a non-dictionary type: {type(params)}"
    except Exception as e:
        return f"Unable to parse: `{paramsTxt}` ({e})"


class IdBytes:
    def __init__(self, src: dict[int, int] | None = None):
        self.ids = src or {}

    def asText(self) -> str:
        return ",".join([f"{value}@{addr}" for addr, value in self.ids.items()])

    def isMatchForPacket(self, packet: bytes):
        for addr, value in self.ids.items():
            if len(packet) >= addr:
                return False
            if packet[addr] != value:
                return False

        return True
