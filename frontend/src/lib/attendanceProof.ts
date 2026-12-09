import { format } from "date-fns";
import { GpsLocation } from "./attendanceGps";

function loadImage(dataUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("Could not restore the captured attendance photo."));
    image.src = dataUrl;
  });
}

export async function renderAttendanceProof(
  canvas: HTMLCanvasElement,
  originalPhoto: string,
  capturedAt: Date,
  location: GpsLocation,
  address: string,
  scale: number,
  event: "checkIn" | "checkOut"
): Promise<string> {
  const image = await loadImage(originalPhoto);
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;

  const context = canvas.getContext("2d");
  if (!context) throw new Error("Could not prepare the attendance photo watermark.");
  context.drawImage(image, 0, 0, canvas.width, canvas.height);

  const leftX = 16 * scale;
  const typeText = event === "checkIn" ? "CLOCK IN" : "CLOCK OUT";
  const timeText = format(capturedAt, "hh:mm a");
  const dateText = format(capturedAt, "EEE, MMM dd, yyyy");
  const locationText = address || `${location.lat.toFixed(4)}, ${location.lng.toFixed(4)}`;
  let currentY = canvas.height - 288 * scale;

  context.font = `bold ${11 * scale}px 'Inter', sans-serif`;
  const typeWidth = context.measureText(typeText).width;
  context.font = `600 ${14 * scale}px 'Inter', sans-serif`;
  const timeWidth = context.measureText(timeText).width;
  const badgeWidth = typeWidth + timeWidth + 38 * scale;
  const badgeHeight = 26 * scale;

  context.fillStyle = "rgba(0, 0, 0, 0.5)";
  context.beginPath();
  if (context.roundRect) context.roundRect(leftX, currentY, badgeWidth, badgeHeight, 8 * scale);
  else context.rect(leftX, currentY, badgeWidth, badgeHeight);
  context.fill();

  context.fillStyle = "#2563eb";
  const pillWidth = typeWidth + 16 * scale;
  const pillHeight = 18 * scale;
  const pillX = leftX + 6 * scale;
  const pillY = currentY + 4 * scale;
  context.beginPath();
  if (context.roundRect) context.roundRect(pillX, pillY, pillWidth, pillHeight, 4 * scale);
  else context.rect(pillX, pillY, pillWidth, pillHeight);
  context.fill();

  context.fillStyle = "#ffffff";
  context.font = `bold ${11 * scale}px 'Inter', sans-serif`;
  context.textBaseline = "middle";
  context.textAlign = "center";
  context.fillText(typeText, pillX + pillWidth / 2, pillY + pillHeight / 2 + scale);
  context.textAlign = "left";
  context.font = `600 ${14 * scale}px 'Inter', sans-serif`;
  context.fillText(timeText, pillX + pillWidth + 8 * scale, currentY + badgeHeight / 2 + scale);

  currentY += badgeHeight + 12 * scale;
  context.fillStyle = "#2563eb";
  context.fillRect(leftX, currentY, 3 * scale, 36 * scale);
  context.shadowColor = "rgba(0,0,0,0.8)";
  context.shadowBlur = 4 * scale;
  context.shadowOffsetX = scale;
  context.shadowOffsetY = scale;
  context.fillStyle = "#ffffff";
  context.font = `500 ${15 * scale}px 'Inter', sans-serif`;
  context.textBaseline = "top";
  context.fillText(dateText, leftX + 12 * scale, currentY);
  context.font = `400 ${13 * scale}px 'Inter', sans-serif`;
  const shortLocation =
    locationText.length > 50 ? `${locationText.substring(0, 50)}...` : locationText;
  context.fillText(shortLocation, leftX + 12 * scale, currentY + 20 * scale);
  context.shadowColor = "transparent";
  context.shadowBlur = 0;
  context.shadowOffsetX = 0;
  context.shadowOffsetY = 0;

  const { addWatermarkToCanvas } = await import("./watermark");
  await addWatermarkToCanvas(context, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.8);
}
