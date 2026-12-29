import React, { useEffect, useRef, useState } from 'react';
import { Crop, Move, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { Button, Modal } from './Primitives';

interface QrCropModalProps {
  open: boolean;
  imageSrc: string | null;
  onClose: () => void;
  onConfirm: (croppedPngBlob: Blob) => Promise<void>;
  uploading?: boolean;
}

const OUTPUT_SIZE = 1024;
const QUIET_ZONE_PX = 48;

export function QrCropModal({ open, imageSrc, onClose, onConfirm, uploading = false }: QrCropModalProps) {
  const frameRef = useRef<HTMLDivElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);

  const [imgSize, setImgSize] = useState<{ w: number; h: number } | null>(null);
  const [frameSize, setFrameSize] = useState<number>(288);
  const [zoom, setZoom] = useState<number>(1);
  const [offset, setOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef<{ pointerX: number; pointerY: number; startX: number; startY: number } | null>(null);

  useEffect(() => {
    if (!open) return;
    setZoom(1);
    setOffset({ x: 0, y: 0 });
    setImgSize(null);
  }, [open, imageSrc]);

  useEffect(() => {
    if (!open || !frameRef.current) return;
    const measure = () => {
      if (frameRef.current) {
        setFrameSize(frameRef.current.clientWidth || 288);
      }
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [open]);

  const baseScale = imgSize ? Math.max(frameSize / imgSize.w, frameSize / imgSize.h) : 1;
  const effectiveScale = baseScale * zoom;
  const dispW = imgSize ? imgSize.w * effectiveScale : frameSize;
  const dispH = imgSize ? imgSize.h * effectiveScale : frameSize;

  const clampOffset = (nx: number, ny: number) => {
    const limitX = Math.max(frameSize * 0.45, dispW / 2 - frameSize * 0.2);
    const limitY = Math.max(frameSize * 0.45, dispH / 2 - frameSize * 0.2);
    return {
      x: Math.max(-limitX, Math.min(limitX, nx)),
      y: Math.max(-limitY, Math.min(limitY, ny)),
    };
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    dragStartRef.current = {
      pointerX: e.clientX,
      pointerY: e.clientY,
      startX: offset.x,
      startY: offset.y,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging || !dragStartRef.current) return;
    const dx = e.clientX - dragStartRef.current.pointerX;
    const dy = e.clientY - dragStartRef.current.pointerY;
    setOffset(clampOffset(dragStartRef.current.startX + dx, dragStartRef.current.startY + dy));
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    setDragging(false);
    dragStartRef.current = null;
  };

  const handleExportAndUpload = async () => {
    const imgEl = imgRef.current;
    if (!imgEl || !imgSize) return;

    const canvas = document.createElement('canvas');
    canvas.width = OUTPUT_SIZE;
    canvas.height = OUTPUT_SIZE;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // Pure white background + quiet zone margin around QR for reliable mobile scanning
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, OUTPUT_SIZE, OUTPUT_SIZE);

    const innerSize = OUTPUT_SIZE - QUIET_ZONE_PX * 2;
    const ratio = innerSize / frameSize;
    const drawW = dispW * ratio;
    const drawH = dispH * ratio;
    const drawX = OUTPUT_SIZE / 2 + offset.x * ratio - drawW / 2;
    const drawY = OUTPUT_SIZE / 2 + offset.y * ratio - drawH / 2;

    ctx.save();
    ctx.beginPath();
    ctx.rect(QUIET_ZONE_PX, QUIET_ZONE_PX, innerSize, innerSize);
    ctx.clip();
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(imgEl, drawX, drawY, drawW, drawH);
    ctx.restore();

    const pngBlob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'));
    if (!pngBlob) return;
    await onConfirm(pngBlob);
  };

  return (
    <Modal open={open} onClose={onClose} title="Crop Your UPI QR Code" maxWidth="max-w-md">
      <div className="space-y-4">
        <p className="text-xs text-gray-600">
          Drag and zoom to center the square UPI QR code inside the green frame. Messora adds a crisp white quiet zone
          and exports a <strong className="text-[#0F3D2E]">1024×1024 lossless PNG</strong>.
        </p>

        {/* 1:1 Interactive Crop Viewport */}
        <div className="flex justify-center">
          <div
            ref={frameRef}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            className="relative aspect-square w-72 sm:w-80 cursor-grab active:cursor-grabbing touch-none overflow-hidden rounded-2xl border-2 border-[#16A34A] bg-white shadow-inner select-none"
          >
            {imageSrc && (
              <img
                ref={imgRef}
                src={imageSrc}
                alt="QR crop source"
                crossOrigin="anonymous"
                draggable={false}
                onLoad={(e) => {
                  const el = e.currentTarget;
                  setImgSize({ w: el.naturalWidth || 512, h: el.naturalHeight || 512 });
                }}
                style={{
                  position: 'absolute',
                  left: '50%',
                  top: '50%',
                  width: `${dispW}px`,
                  height: `${dispH}px`,
                  maxWidth: 'none',
                  maxHeight: 'none',
                  transform: `translate(calc(-50% + ${offset.x}px), calc(-50% + ${offset.y}px))`,
                }}
              />
            )}

            {/* Rule-of-thirds corner framing overlay (pointer-events-none) */}
            <div className="pointer-events-none absolute inset-3 rounded-xl border border-dashed border-[#15803D]/60" />
            <div className="pointer-events-none absolute bottom-2 right-2 flex items-center gap-1 rounded-full bg-[#0F3D2E]/85 px-2.5 py-1 text-[11px] font-semibold text-white">
              <Move className="h-3 w-3" />
              <span>Drag to position</span>
            </div>
          </div>
        </div>

        {/* Zoom Slider + Reset */}
        <div className="space-y-2 rounded-2xl border border-gray-200 bg-[#FAFBF9] p-3.5">
          <div className="flex items-center justify-between text-xs font-bold text-[#0F3D2E]">
            <span className="flex items-center gap-1.5">
              <ZoomIn className="h-3.5 w-3.5 text-[#16A34A]" />
              Zoom ({zoom.toFixed(2)}×)
            </span>
            <button
              type="button"
              onClick={() => {
                setZoom(1);
                setOffset({ x: 0, y: 0 });
              }}
              className="inline-flex items-center gap-1 text-xs font-semibold text-gray-600 hover:text-gray-900"
            >
              <RotateCcw className="h-3 w-3" />
              <span>Reset</span>
            </button>
          </div>
          <div className="flex items-center gap-2.5">
            <ZoomOut className="h-4 w-4 shrink-0 text-gray-400" />
            <input
              type="range"
              min={0.85}
              max={4}
              step={0.05}
              value={zoom}
              onChange={(e) => setZoom(parseFloat(e.target.value))}
              className="h-2 w-full cursor-pointer accent-[#16A34A]"
              aria-label="Zoom QR image"
            />
            <ZoomIn className="h-4 w-4 shrink-0 text-gray-600" />
          </div>
        </div>

        <div className="flex gap-2.5">
          <Button type="button" variant="outline" className="min-h-[48px] flex-1" onClick={onClose} disabled={uploading}>
            Cancel
          </Button>
          <Button
            type="button"
            className="min-h-[48px] flex-1"
            onClick={() => void handleExportAndUpload()}
            disabled={uploading || !imgSize}
          >
            <Crop className="h-4 w-4" />
            <span>{uploading ? 'Uploading PNG...' : 'Crop & Save QR'}</span>
          </Button>
        </div>
      </div>
    </Modal>
  );
}
