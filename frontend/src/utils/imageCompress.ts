export interface CompressedImageResult {
  blob: Blob;
  mimeType: string;
  sha256Hex: string;
  fileName: string;
}

async function computeSha256Hex(buffer: ArrayBuffer): Promise<string> {
  const hashBuffer = await crypto.subtle.digest('SHA-256', buffer);
  return Array.from(new Uint8Array(hashBuffer))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

export async function compressImageToWebP(
  file: File,
  options: { maxWidth?: number; targetMaxBytes?: number } = {}
): Promise<CompressedImageResult> {
  const maxWidth = options.maxWidth ?? 1200;
  const targetMaxBytes = options.targetMaxBytes ?? 250 * 1024;

  const bitmap = await createImageBitmap(file);
  const scale = bitmap.width > maxWidth ? maxWidth / bitmap.width : 1;
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    throw new Error('Canvas 2D context unavailable');
  }
  ctx.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();

  const encode = (type: string, quality: number) =>
    new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, quality));

  let mimeType = 'image/webp';
  let quality = 0.82;
  let blob = await encode(mimeType, quality);
  if (!blob || blob.type !== 'image/webp') {
    mimeType = 'image/jpeg';
    blob = await encode(mimeType, quality);
  }
  while (blob && blob.size > targetMaxBytes && quality > 0.45) {
    quality -= 0.1;
    blob = await encode(mimeType, quality);
  }
  if (!blob) {
    throw new Error('Failed to compress image');
  }

  const sha256Hex = await computeSha256Hex(await blob.arrayBuffer());
  const baseName = file.name.replace(/\.[^.]+$/, '');
  const ext = mimeType === 'image/webp' ? 'webp' : 'jpg';
  return { blob, mimeType, sha256Hex, fileName: `${baseName}.${ext}` };
}

export async function sha256File(file: File): Promise<string> {
  return computeSha256Hex(await file.arrayBuffer());
}
