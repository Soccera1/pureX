"""Build matrix/TRC display profiles from RGB gamma adjustments with Little CMS."""
from ctypes import CDLL, POINTER, Structure, c_double, c_int, c_uint32, c_void_p, byref
from ctypes.util import find_library


class Primary(Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("Y", c_double)]


def display_profile(gamma):
    if len(gamma) != 3 or not all(.5 <= n <= 2 for n in gamma):
        raise ValueError("Expected three channel adjustments between 0.5 and 2.")
    library = find_library("lcms2")
    if not library:
        raise ValueError("Install Little CMS 2 to save display profiles.")
    cms = CDLL(library)
    cms.cmsBuildGamma.argtypes = [c_void_p, c_double]
    cms.cmsBuildGamma.restype = c_void_p
    cms.cmsFreeToneCurve.argtypes = [c_void_p]
    cms.cmsFreeToneCurve.restype = None
    cms.cmsCreateRGBProfile.argtypes = [POINTER(Primary), POINTER(Primary), POINTER(c_void_p)]
    cms.cmsCreateRGBProfile.restype = c_void_p
    cms.cmsCloseProfile.argtypes = [c_void_p]
    cms.cmsSaveProfileToMem.argtypes = [c_void_p, c_void_p, POINTER(c_uint32)]
    cms.cmsSaveProfileToMem.restype = c_int
    white = Primary(.3127, .3290, 1)
    primaries = (Primary * 3)(Primary(.64, .33, 1), Primary(.30, .60, 1), Primary(.15, .06, 1))
    curves = (c_void_p * 3)()
    profile = None
    try:
        for i, adjustment in enumerate(gamma):
            curves[i] = cms.cmsBuildGamma(None, 2.2 / adjustment)
            if not curves[i]:
                raise ValueError("Could not build the tone curve.")
        profile = cms.cmsCreateRGBProfile(byref(white), primaries, curves)
        length = c_uint32()
        if not profile or not cms.cmsSaveProfileToMem(profile, None, byref(length)):
            raise ValueError("Could not create the profile.")
        from ctypes import create_string_buffer
        data = create_string_buffer(length.value)
        if not cms.cmsSaveProfileToMem(profile, data, byref(length)):
            raise ValueError("Could not encode the profile.")
        return data.raw
    finally:
        if profile:
            cms.cmsCloseProfile(profile)
        for curve in curves:
            if curve:
                cms.cmsFreeToneCurve(curve)
