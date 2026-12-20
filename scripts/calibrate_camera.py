"""Collect original Gray8 chessboards, calibrate on PC, export a nearest-neighbor Flash LUT.

Use Python with OpenCV/numpy/pyserial/Pillow. Camera format/rotation must match
the exported application Gray8; this script never captures the LCD overlay.
"""
from __future__ import annotations
import argparse
from datetime import datetime
import json
from pathlib import Path
import time

import cv2
import numpy as np

ROOT=Path(__file__).resolve().parent.parent
W,H=160,120

def detect(gray, cols, rows):
    ok,corners=cv2.findChessboardCornersSB(gray,(cols,rows),cv2.CALIB_CB_NORMALIZE_IMAGE)
    return corners if ok else None

def save_png(path,image):
    ok,encoded=cv2.imencode('.png',image)
    if not ok: raise OSError(f'Could not encode PNG: {path}')
    encoded.tofile(path)

def object_grid(cols,rows,square):
    points=np.zeros((cols*rows,3),np.float64)
    points[:,:2]=np.mgrid[0:cols,0:rows].T.reshape(-1,2)*square
    return points

def solve_views(objects,corners,size,model):
    if model=='pinhole':
        rms,K,D,rvecs,tvecs=cv2.calibrateCamera(
            [p.astype(np.float32) for p in objects],
            [p.astype(np.float32) for p in corners],size,None,None)
    else:
        rms,K,D,rvecs,tvecs=cv2.fisheye.calibrate(
            [p.reshape(-1,1,3).astype(np.float64) for p in objects],
            [p.reshape(-1,1,2).astype(np.float64) for p in corners],size,
            np.eye(3),np.zeros((4,1)),
            flags=cv2.fisheye.CALIB_RECOMPUTE_EXTRINSIC|cv2.fisheye.CALIB_FIX_SKEW,
            criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,150,1e-8))
    errors=[]
    for obj,points,r,t in zip(objects,corners,rvecs,tvecs):
        if model=='pinhole': projected,_=cv2.projectPoints(obj,r,t,K,D)
        else: projected,_=cv2.fisheye.projectPoints(obj.reshape(-1,1,3),r,t,K,D)
        errors.append(float(np.sqrt(np.mean(np.sum((projected.reshape(-1,2)-points.reshape(-1,2))**2,axis=1)))))
    if not np.isfinite(K).all() or not np.isfinite(D).all() or K[0,0]<=0 or K[1,1]<=0:
        raise ValueError('Invalid calibration result; collect more diverse clear poses')
    return float(rms),K,D,errors

def make_map(K,D,size,model,alpha):
    if model=='pinhole':
        newK,roi=cv2.getOptimalNewCameraMatrix(K,D,size,alpha,size)
        mx,my=cv2.initUndistortRectifyMap(K,D,None,newK,size,cv2.CV_32FC1)
    else:
        newK=cv2.fisheye.estimateNewCameraMatrixForUndistortRectify(K,D,size,np.eye(3),balance=alpha)
        mx,my=cv2.fisheye.initUndistortRectifyMap(K,D,np.eye(3),newK,size,cv2.CV_32FC1)
        roi=None
    # Destination->source nearest sampling, with a distinct outside sentinel.
    x=np.rint(mx).astype(np.int32); y=np.rint(my).astype(np.int32)
    w,h=size; valid=(x>=0)&(x<w)&(y>=0)&(y<h)
    indices=np.full((h,w),65535,np.uint16)
    indices[valid]=(y[valid]*w+x[valid]).astype(np.uint16)
    return indices,newK,roi,mx,my

def remap_lut(gray,indices):
    flat=gray.ravel(); result=np.zeros(indices.shape,np.uint8)
    valid=indices<flat.size; result[valid]=flat[indices[valid]]
    return result

def export_code(directory,indices,rotation,model):
    h,w=indices.shape
    if w*h>=65535: raise ValueError('uint16 LUT size exceeded')
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
    header=f'''#ifndef CAMERA_CALIBRATION_MAP_H
#define CAMERA_CALIBRATION_MAP_H
#include "camera_undistort.h"
/* Generated from measured {model} calibration of application Gray8.
 * Target location: Lib/cam/Include/camera_calibration_map.h + Lib/cam/Source/camera_calibration_map.c */
#define CAMERA_CALIBRATION_ROTATE_180 {int(rotation==180)}
#define CAMERA_CALIBRATION_SENSOR 1
extern const GrayRemap camera_calibration_map;
#endif
'''
    rows=['    '+','.join(str(int(x))+'U' for x in indices.ravel()[i:i+16])+',' for i in range(0,w*h,16)]
    source='''#include "camera_calibration_map.h"
/* Destination pixel -> original application Gray8 source index. */
static const uint16_t indices[] = {
'''+ '\n'.join(rows)+f'\n}};\nconst GrayRemap camera_calibration_map = {{{w}U,{h}U,{w*h}U,indices}};\n'
    for name,text in [('camera_calibration_map.h',header),('camera_calibration_map.c',source)]:
        (directory/name).write_bytes(text.replace('\n','\r\n').encode('gbk'))

def collect(args):
    # Import serial only for actual acquisition, and reuse the tested CAM1 parser.
    import serial
    from capture_camera_uart import packets_from_buffer,save_frame
    args.out.mkdir(parents=True,exist_ok=True)
    if any(args.out.glob('pose_*.png')):
        raise ValueError('Collection directory already contains poses; choose a new directory')
    print('Print 8x6 squares / 7x5 INNER corners at 100%. Keep camera focus/output settings fixed.')
    print('Use a flat board, keep vehicle stopped, close serial monitors. Every Enter captures ONE pose.')
    print('Vary center/corners, distance and tilt; do not use 15 identical front-facing views.')
    accepted=[]
    for pose in range(1,args.views+1):
        while True:
            input(f'Pose {pose}/{args.views}: position board and press Enter (Ctrl+C to stop): ')
            counters={'header_errors':0,'crc_errors':0}; buffer=bytearray(); frames={}; seen=set()
            started=time.monotonic()
            with serial.Serial(args.port,115200,timeout=.2,write_timeout=1) as conn:
                conn.reset_input_buffer()
                if conn.write(b'C')!=1: raise OSError('Could not send C command')
                while time.monotonic()-started<45 and len(seen)<9:
                    buffer.extend(conn.read(4096))
                    for kind,seq,dropped,payload in packets_from_buffer(buffer,counters):
                        seen.add((kind,seq))
                        if kind=='F': frames[seq]=payload
                        if kind=='P':
                            pattern=np.repeat(np.array([0,85,170,255],np.uint8),W//4)
                            if not np.array_equal(np.frombuffer(payload,np.uint8).reshape(H,W),np.tile(pattern,(H,1))):
                                raise ValueError('Serial pattern validation failed')
            if counters['crc_errors'] or counters['header_errors']:
                raise ValueError('CAM1 CRC/header errors; resolve transport before calibration')
            if ('P',0) not in seen: raise ValueError('Missing verified serial test pattern')
            best=None; score=-1.0
            capture_dir=args.out/f'pose_{pose:02d}_capture_{datetime.now():%H%M%S}'
            capture_dir.mkdir(exist_ok=True)
            for seq,payload in frames.items():
                gray=save_frame(capture_dir,f'frame_{seq:02d}',payload)
                corners=detect(gray,args.cols,args.rows)
                if corners is not None:
                    sharp=float(cv2.Laplacian(gray,cv2.CV_32F).var())
                    if sharp>score: score=sharp; best=(gray,corners,seq)
            if best is None:
                print('No complete chessboard found. Raw frames saved; improve framing/focus/light and retry.')
                continue
            gray,corners,seq=best
            name=f'pose_{pose:02d}.png'; save_png(args.out/name,gray)
            overlay=cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
            cv2.drawChessboardCorners(overlay,(args.cols,args.rows),corners,True)
            save_png(args.out/f'corners_{pose:02d}.png',overlay)
            accepted.append({'file':name,'selected_sequence':seq,'sharpness':score,'crc_checked':True})
            (args.out/'collection.json').write_text(json.dumps({'width':W,'height':H,
                'rotation':args.input_rotation,'inner_corners':[args.cols,args.rows],
                'data_origin':'hardware_uart_application_Gray8','views':accepted},indent=2),encoding='utf-8')
            print(f'Saved {name}, all {args.cols*args.rows} corners detected, CRC checked.')
            break

def fit(args):
    args.out.mkdir(parents=True,exist_ok=True)
    files=sorted(args.images.glob(args.pattern)); objects=[]; corners=[]; used=[]; skipped=[]; size=None
    grid=object_grid(args.cols,args.rows,args.square_mm)
    for p in files:
        # imdecode supports Windows Unicode paths, unlike some OpenCV imread builds.
        gray=cv2.imdecode(np.fromfile(p,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
        if gray is None: skipped.append({'file':str(p),'reason':'unreadable'}); continue
        current=(gray.shape[1],gray.shape[0])
        if size is None: size=current
        if current!=size: raise ValueError('Mixed image sizes: calibration input must match one fixed format')
        found=detect(gray,args.cols,args.rows)
        if found is None: skipped.append({'file':str(p),'reason':'corners not found'}); continue
        if any(float(np.mean(np.linalg.norm(found.reshape(-1,2)-previous.reshape(-1,2),axis=1)))<2.
               for previous in corners):
            skipped.append({'file':str(p),'reason':'near-duplicate pose (<2 px average corner displacement)'})
            continue
        objects.append(grid.copy()); corners.append(found); used.append(p)
    if len(used)<10: raise ValueError(f'Only {len(used)} valid poses; collect at least 10, preferably 15-25 diverse poses')
    if size!=(W,H): raise ValueError('Current firmware expects 160x120 application Gray8; do not silently resize')
    rms,K,D,errors=solve_views(objects,corners,size,args.model)
    indices,newK,roi,mx,my=make_map(K,D,size,args.model,args.alpha)
    report={'model':args.model,'width':size[0],'height':size[1],'input_rotation':args.input_rotation,
            'inner_corners':[args.cols,args.rows],'square_mm':args.square_mm,'rms_pixels':rms,
            'K':K.tolist(),'D':D.ravel().tolist(),'new_K':newK.tolist(),'alpha':args.alpha,
            'roi':list(roi) if roi is not None else None,'valid_pixel_fraction':float(np.mean(indices<65535)),
            'views':[{'file':str(p),'rms_pixels':e} for p,e in zip(used,errors)],'skipped':skipped,
            'validation':'Fit residual only; verify straight lines on independent images before board acceptance'}
    (args.out/'calibration.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    np.save(args.out/'source_indices.npy',indices)
    for i,p in enumerate(used[:5]):
        gray=cv2.imdecode(np.fromfile(p,np.uint8),cv2.IMREAD_GRAYSCALE)
        save_png(args.out/f'preview_{i+1:02d}.png',np.hstack([gray,remap_lut(gray,indices)]))
    print(f'{len(used)} views, RMS={rms:.4f} px; inspect calibration.json and raw/corrected previews.')
    if rms>args.max_rms or max(errors)>args.max_rms or report['valid_pixel_fraction']<.5:
        raise ValueError('Calibration quality gate failed; no production LUT exported. Improve poses/model.')
    if args.export_code:
        export_code(args.export_code,indices,args.input_rotation,args.model)
        print(f'Exported measured LUT to {args.export_code}; copy camera_calibration_map.c/.h into Lib/cam/Source and Lib/cam/Include, then rebuild.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    for cmd in ['collect','fit']:
        p=sub.add_parser(cmd)
        p.add_argument('--cols',type=int,default=7,help='INNER corner columns')
        p.add_argument('--rows',type=int,default=5,help='INNER corner rows')
        p.add_argument('--input-rotation',type=int,choices=[0,180],default=180)
        p.add_argument('--out',type=Path,required=True)
        if cmd=='collect':
            p.add_argument('--port',required=True)
            p.add_argument('--views',type=int,default=15)
        else:
            p.add_argument('--images',type=Path,required=True)
            p.add_argument('--pattern',default='pose_*.png')
            p.add_argument('--square-mm',type=float,default=25.)
            p.add_argument('--model',choices=['pinhole','fisheye'],default='pinhole')
            p.add_argument('--alpha',type=float,default=0.,help='0=crop invalid borders, 1=retain wider view')
            p.add_argument('--max-rms',type=float,default=1.)
            p.add_argument('--export-code',type=Path)
    args=parser.parse_args()
    if args.cols<2 or args.rows<2: parser.error('At least 2x2 inner corners required')
    if args.command=='collect' and args.views<10: parser.error('Collect at least 10 distinct poses')
    if args.command=='fit' and (args.square_mm<=0 or not 0<=args.alpha<=1 or args.max_rms<=0):
        parser.error('Invalid square size, alpha, or RMS threshold')
    try: collect(args) if args.command=='collect' else fit(args)
    except (ValueError,OSError,cv2.error) as exc: parser.exit(1,f'Calibration failed: {exc}\n')

if __name__=='__main__': main()
