"""Experimental TrOCR crop transforms for a private-model comparison."""
from PIL import Image, ImageFilter

from prescription.photo import enabled, illumination

CLEANUP_STEPS=("contrast","gray","denoise","upscale")

def crop_cleanup(im, steps):
    """Experimental non-binary cleanup. Keep the original aspect and evidence."""
    if "contrast" in steps:
        im=illumination(im)
    if "gray" in steps:
        im=im.convert("L").convert("RGB")
    if "denoise" in steps:
        im=im.filter(ImageFilter.SMOOTH)
    if "upscale" in steps and im.height<256:
        factor=min(256/im.height,2048/im.width)
        if factor>1:
            im=im.resize((round(im.width*factor),round(im.height*factor)),Image.Resampling.BICUBIC)
    return im


def recognition_image(im):
    return crop_cleanup(im,CLEANUP_STEPS) if enabled("CROP_CLEANUP") else im
