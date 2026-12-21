"""Document geometry and local luminance helpers for still photos."""
import os

import numpy as np
from PIL import Image, ImageFilter


def enabled(step, default=False):
    return os.environ.get("RX_"+step, "1" if default else "0") == "1"


def background_difference(im, radius):
    gray = im.convert("L")
    return (np.asarray(gray.filter(ImageFilter.GaussianBlur(radius)), dtype=np.int16)
            - np.asarray(gray))


def projection(source, target):
    """Solve a homography mapping four 2D source points to target points."""
    rows, values = [], []
    for (x, y), (u, v) in zip(source, target):
        rows.extend(([x,y,1,0,0,0,-u*x,-u*y], [0,0,0,x,y,1,-v*x,-v*y]))
        values.extend((u,v))
    return np.append(np.linalg.solve(rows, values), 1).reshape(3,3)


def project(matrix, points):
    homogeneous = np.column_stack((points, np.ones(len(points)))) @ matrix.T
    return homogeneous[:, :2] / homogeneous[:, 2:]


def _edge(samples, bound):
    """Fit the visible endpoints of a straight paper edge, rejecting outliers."""
    if len(samples) < 11:
        return None
    positions, values = np.asarray(samples).T
    left, right = np.triu_indices(len(positions), 1)
    slope = np.median((values[right]-values[left])/(positions[right]-positions[left]))
    intercept = np.median(values-slope*positions)
    keep = abs(values-(positions*slope+intercept)) <= max(2, .013*bound)
    if keep.sum() < .8*len(values):
        return None
    return np.polyfit(positions[keep], values[keep], 1)


def paper_quad(im):
    """Find a detached light sheet on a darker surface. Skip uncertain borders."""
    sample = im.convert("L")
    sample.thumbnail((420,420))
    g = np.asarray(sample)
    h,w = g.shape
    if min(w,h)<100:
        return None
    rim=max(2,min(w,h)//30)
    border=np.concatenate((g[:rim].ravel(),g[-rim:].ravel(),
                           g[:,:rim].ravel(),g[:,-rim:].ravel()))
    outer=float(np.median(border))
    inner=float(np.percentile(g[h//4:3*h//4,w//4:3*w//4],70))
    if inner-outer<42:
        return None
    threshold=outer+.34*(inner-outer)
    fits=[]
    for grid in (g,g.T):
        length,width=grid.shape
        starts,ends=[],[]
        for i in np.linspace(.28*length,.72*length,19,dtype=int):
            bright=np.flatnonzero(np.convolve((grid[i]>threshold).astype(float), np.ones(5),"same")>=4)
            if len(bright)<.35*width:
                continue
            a,b=bright[0],bright[-1]
            if a<2 or b>=width-2:
                continue
            starts.append((i,a));ends.append((i,b))
        fits.extend((_edge(starts,width),_edge(ends,width)))
    if any(edge is None for edge in fits):
        return None
    left,right,top,bottom=fits
    corners=[]
    for side,level in ((left,top),(right,top),(right,bottom),(left,bottom)):
        denom=1-side[0]*level[0]
        if abs(denom)<.65:
            return None
        x=(side[1]+side[0]*level[1])/denom
        y=level[0]*x+level[1]
        if not rim*.4<x<w-rim*.4 or not rim*.4<y<h-rim*.4:
            return None
        corners.append([x,y])
    q=np.asarray(corners)
    edges=np.roll(q,-1,axis=0)-q
    cross=edges[:,0]*np.roll(edges[:,1],-1)-edges[:,1]*np.roll(edges[:,0],-1)
    area=abs(np.dot(q[:,0],np.roll(q[:,1],-1))-np.dot(q[:,1],np.roll(q[:,0],-1)))/2
    if np.any(cross<=0) or not .30*w*h<area<.96*w*h:
        return None
    if max(abs(left[0]),abs(right[0]),abs(top[0]),abs(bottom[0]))<.018:
        return None
    return q*[im.width/w,im.height/h]


def rectification(im):
    """Return a rectified raster and its output-to-source pixel transform."""
    if not enabled("RECTIFY",True):
        return im,None
    quad=paper_quad(im)
    if quad is None:
        return im,None
    q0,q1,q2,q3=quad
    w=round(max(np.linalg.norm(q1-q0),np.linalg.norm(q2-q3)))
    h=round(max(np.linalg.norm(q3-q0),np.linalg.norm(q2-q1)))
    if min(w,h)<80 or w*h>16_000_000:
        return im,None
    try:
        matrix=projection([(0,0),(w,0),(w,h),(0,h)],quad)
    except np.linalg.LinAlgError:
        return im,None
    warped=im.transform((w,h),Image.Transform.PERSPECTIVE,matrix.ravel()[:8],
                        resample=Image.Resampling.BICUBIC,fillcolor="white")
    return warped,matrix


def mapped_box(box, matrix):
    x,y,w,h=box
    points=project(np.asarray(matrix),[(x,y),(x+w,y),(x+w,y+h),(x,y+h)])
    low=points.min(axis=0)
    extent=points.max(axis=0)-low
    return [*low.tolist(),*extent.tolist()]


def illumination(im):
    """Estimate a smooth paper background while preserving colored ink."""
    gray=im.convert("L")
    gray.thumbnail((240,240))
    gray=gray.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(11))
    base=np.asarray(gray.resize(im.size,Image.Resampling.BILINEAR),dtype=np.float32)
    gain=np.clip(235/np.maximum(base,70),1,2.5)
    return Image.fromarray(np.clip(np.asarray(im)*gain[:,:,None],0,255).astype(np.uint8))


def deskew(im):
    """Search small angles by row projection on a bounded, contrast-only mask."""
    small=im.copy()
    small.thumbnail((420,420))
    ink=background_difference(small,max(3,small.width/60))>27
    ink[:,:max(1,small.width//40)]=False
    ink[:,-max(1,small.width//40):]=False
    if not .003<ink.mean()<.20:
        return im,None
    mask=Image.fromarray(ink.astype(np.uint8)*255)
    def score(angle):
        rows=(np.asarray(mask.rotate(angle))>0).sum(axis=1).astype(float)
        return (rows**2).sum()/max(1,rows.sum())
    original=score(0)
    best=max(range(-7,8),key=score)
    if abs(best)<2 or abs(best)==7 or score(best)<1.18*original:
        return im,None
    ang=np.deg2rad(best)
    cos,sin=np.cos(ang),np.sin(ang)
    w,h=im.size
    out=(int(np.ceil(w*abs(cos)+h*abs(sin))),int(np.ceil(h*abs(cos)+w*abs(sin))))
    if out[0]*out[1]>16_000_000:
        return im,None
    linear=np.array([[cos,-sin],[sin,cos]])
    offset=np.array([w,h])/2-linear@(np.array(out)/2)
    matrix=np.eye(3)
    matrix[:2,:2]=linear
    matrix[:2,2]=offset
    return im.transform(out,Image.Transform.AFFINE,matrix[:2].ravel(),
                        resample=Image.Resampling.BICUBIC,fillcolor="white"),matrix


def normalize(im):
    result,matrix=rectification(im)
    changed=matrix is not None
    if enabled("ILLUMINATION"):
        result=illumination(result)
        changed=True
    if matrix is None and enabled("DESKEW"):
        result,matrix=deskew(result)
        changed=changed or matrix is not None
    return result,(np.eye(3) if changed and matrix is None else matrix)

def uneven_light(im):
    small=im.convert("L")
    small.thumbnail((100,100))
    w,h=small.size
    center=small.crop((w//6,h//6,w-w//6,h-h//6))
    low,high=np.percentile(np.asarray(center.filter(ImageFilter.GaussianBlur(4))),[10,90])
    return high-low>42


def reshoot_hint(im, *, check_angle=False):
    if uneven_light(im):
        return "Uneven light or shadows. Retake the photo flat in even light with all four page edges visible."
    if check_angle:
        small=im.convert("L")
        small.thumbnail((240,240))
        gray=np.asarray(small)
        h,w=gray.shape
        if min(w,h)>=80:
            edges=np.concatenate((gray[:3].ravel(),gray[-3:].ravel(),
                                  gray[:,:3].ravel(),gray[:,-3:].ravel()))
            center=gray[h//4:3*h//4,w//4:3*w//4]
            if np.percentile(center,70)-float(np.median(edges))>65:
                return "The page edges could not be aligned. Retake it flat with all four corners visible."
    return None
