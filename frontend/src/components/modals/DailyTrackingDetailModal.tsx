import React, { useState, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { X, Calendar, Clock, MapPin, Image as ImageIcon, Navigation } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import api from "@/lib/api";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { formatLocalAttendanceTime } from "@/lib/attendanceTime";

interface JourneyPoint {
  lat: number;
  lng: number;
  timestamp: string;
  accuracyMeters: number;
  clientPointId: string;
}

interface JourneyObservation {
  clientPointId: string;
  latitude: number;
  longitude: number;
  accuracyMeters: number;
  acquiredAt: string;
  receivedAt: string;
  observationType: string;
  speedMetersPerSecond: number | null;
  qualityStatus: "accepted" | "coarse" | "excluded";
  distanceIncluded: boolean;
  exclusionReason: string | null;
}

interface TrackingGap {
  from: string;
  to: string;
  durationSeconds: number;
}

interface AttendanceJourney {
  trackingId: string;
  trackingType: string;
  purpose: string;
  attendanceEntryId: string | null;
  employee: { id: string; employeeId: string; name: string };
  checkIn: {
    time: string;
    latitude: number | null;
    longitude: number | null;
    accuracyMeters: number | null;
    timestamp: string | null;
    photo: string | null;
  };
  checkOut: {
    time: string | null;
    latitude: number | null;
    longitude: number | null;
    accuracyMeters: number | null;
    timestamp: string | null;
    photo: string | null;
  };
  workingDurationSeconds: number | null;
  recordedDistanceMeters: number;
  travelDistance: number;
  trackingQualityStatus: string;
  acceptedPointCount: number;
  excludedPointCount: number;
  routeSegments: JourneyPoint[][];
  trackingGaps: TrackingGap[];
  observations: JourneyObservation[];
}

interface DailyTrackingDetailModalProps {
  isOpen: boolean;
  onClose: () => void;
  employeeId: string;
  date: string;
  trackingId?: string;
  initialData?: any;
}

function FitJourneyBounds({ points }: { points: Array<[number, number]> }) {
  const map = useMap();
  useEffect(() => {
    if (points.length === 0) return;
    map.fitBounds(L.latLngBounds(points), { padding: [24, 24], maxZoom: 16 });
  }, [map, points]);
  return null;
}

function JourneyMap({
  journey,
  routeCoordinates,
  endpointCoordinates,
}: {
  journey: AttendanceJourney;
  routeCoordinates: Array<Array<[number, number]>>;
  endpointCoordinates: Array<{ label: string; coordinates: [number, number]; accuracyMeters: number | null; photo: string | null }>;
}) {
  const points = [
    ...routeCoordinates.flat(),
    ...endpointCoordinates.map((endpoint) => endpoint.coordinates),
  ];
  const center = points[0] ?? [0, 0];
  const startIcon = L.divIcon({
    className: "",
    html: '<div style="background:#16a34a;color:white;border:2px solid white;border-radius:9999px;padding:4px 7px;font-size:11px;font-weight:700;box-shadow:0 1px 5px #0005">START</div>',
    iconSize: [52, 24],
    iconAnchor: [26, 12],
  });
  const endIcon = L.divIcon({
    className: "",
    html: '<div style="background:#dc2626;color:white;border:2px solid white;border-radius:9999px;padding:4px 7px;font-size:11px;font-weight:700;box-shadow:0 1px 5px #0005">END</div>',
    iconSize: [44, 24],
    iconAnchor: [22, 12],
  });

  return (
    <div className="h-[360px] w-full overflow-hidden rounded-lg border">
      <MapContainer center={center} zoom={13} scrollWheelZoom className="h-full w-full">
        <FitJourneyBounds points={points} />
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {routeCoordinates.map((segment, index) => (
          <React.Fragment key={`segment-${index}`}>
            {segment.length > 1 && (
              <Polyline positions={segment} pathOptions={{ color: "#2563eb", weight: 5 }} />
            )}
            {segment.map((position, pointIndex) => (
              <CircleMarker
                key={`${index}-${pointIndex}`}
                center={position}
                radius={4}
                pathOptions={{ color: "#1d4ed8", fillColor: "#60a5fa", fillOpacity: 1 }}
              />
            ))}
          </React.Fragment>
        ))}
        {endpointCoordinates.map((endpoint) => (
          <Marker
            key={endpoint.label}
            position={endpoint.coordinates}
            icon={endpoint.label === "Check-In" ? startIcon : endIcon}
          >
            <Popup>
              <strong>{endpoint.label}</strong>
              <br />
              {formatLocalAttendanceTime(endpoint.label === "Check-In" ? journey.checkIn.time : journey.checkOut.time)}
              <br />
              Accuracy: {endpoint.accuracyMeters == null ? "unknown" : `±${Math.round(endpoint.accuracyMeters)} m`}
            </Popup>
          </Marker>
        ))}
      </MapContainer>
    </div>
  );
}

const LocationCell = ({ value, label }: { value: string | null; label: string }) => {
  const [address, setAddress] = useState<string | null>(null);
  const isCoords = value && value.match(/^-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?$/);
  
  useEffect(() => {
    if (isCoords) {
      const [lat, lng] = value.split(',').map(s => s.trim());
      const cacheKey = `geocode_${lat}_${lng}`;
      const cached = sessionStorage.getItem(cacheKey);
      if (cached) {
        setAddress(cached);
        return;
      }
      fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lng}`, {
        headers: { 'Accept-Language': 'en-US,en;q=0.9' }
      })
      .then(res => res.json())
      .then(data => {
        if (data && data.address) {
          const parts = [];
          if (data.address.suburb) parts.push(data.address.suburb);
          if (data.address.city || data.address.town || data.address.village) parts.push(data.address.city || data.address.town || data.address.village);
          if (data.address.state) parts.push(data.address.state);
          const shortAddress = parts.join(', ') || data.display_name;
          setAddress(shortAddress || `Coordinates: ${lat}, ${lng}`);
          sessionStorage.setItem(cacheKey, shortAddress || `Coordinates: ${lat}, ${lng}`);
        } else {
          setAddress(`Coordinates: ${lat}, ${lng}`);
        }
      })
      .catch(() => setAddress(`Coordinates: ${lat}, ${lng}`));
    } else {
      setAddress(value);
    }
  }, [value, isCoords]);

  if (!value) return <span className="text-sm text-muted-foreground">Not recorded</span>;

  const displayLocation = address || (isCoords ? "Loading..." : value);

  return (
    <div className="flex items-start gap-2 mt-2">
      <MapPin className="w-4 h-4 text-primary shrink-0 mt-0.5" />
      <div>
        <p className="text-xs text-muted-foreground">{label} Location</p>
        {isCoords ? (
          <a 
            href={`https://www.google.com/maps?q=${value.replace(/\s+/g, '')}`}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm font-medium text-primary hover:underline"
            title="View on Maps"
          >
            {displayLocation}
          </a>
        ) : (
          <span className="text-sm font-medium">{displayLocation}</span>
        )}
      </div>
    </div>
  );
};

export function DailyTrackingDetailModal({
  isOpen,
  onClose,
  employeeId,
  date,
  trackingId: selectedTrackingId,
  initialData,
}: DailyTrackingDetailModalProps) {
  const [fullScreenPhoto, setFullScreenPhoto] = useState<string | null>(null);
  const trackingId = selectedTrackingId || initialData?.trackingId || initialData?.id;

  const { data: trackingData, isLoading } = useQuery({
    queryKey: ["dailyTracking", employeeId, date, trackingId],
    queryFn: async () => {
      const params = new URLSearchParams({ date });
      if (trackingId) params.set("trackingId", trackingId);
      const response = await api.get(`/api/ops/tracking-entries/daily-tracking/${employeeId}/?${params}`);
      return response.data;
    },
    enabled: isOpen && !!employeeId && !!date,
  });
  const isAttendanceShift = initialData?.trackingType === "attendance_shift";
  const {
    data: journey,
    isLoading: isJourneyLoading,
    isError: isJourneyError,
    error: journeyError,
    refetch: refetchJourney,
  } = useQuery<AttendanceJourney>({
    queryKey: ["attendanceJourney", trackingId, date],
    queryFn: async () => {
      if (!trackingId) throw new Error("Select an attendance shift to view its journey.");
      const response = await api.get(
        `/api/ops/tracking-entries/${encodeURIComponent(trackingId)}/journey/?date=${encodeURIComponent(date)}`,
      );
      return response.data as AttendanceJourney;
    },
    enabled: isOpen && !!trackingId && isAttendanceShift,
    retry: 1,
  });
  const isDetailLoading = isAttendanceShift ? isJourneyLoading : isLoading;

  const apiEmployee = trackingData?.employee || {};
  const coordinateString = (latitude?: number | null, longitude?: number | null) =>
    latitude != null && longitude != null ? `${latitude},${longitude}` : null;
  const employee = journey ? {
    name: journey.employee.name,
    role: initialData?.role || apiEmployee.role || "Employee",
    department: initialData?.department || apiEmployee.department || "",
    checkInTime: formatLocalAttendanceTime(journey.checkIn.time),
    checkOutTime: journey.checkOut.time ? formatLocalAttendanceTime(journey.checkOut.time) : "",
    checkInLocation: coordinateString(journey.checkIn.latitude, journey.checkIn.longitude),
    checkOutLocation: coordinateString(journey.checkOut.latitude, journey.checkOut.longitude),
    checkInPhoto: journey.checkIn.photo,
    checkOutPhoto: journey.checkOut.photo,
    meterPhoto: null,
  } : {
    name: initialData?.employeeName || apiEmployee.name || "",
    role: initialData?.role || apiEmployee.role || "",
    department: initialData?.department || apiEmployee.department || "",
    checkInTime: initialData?.checkInTime || apiEmployee.checkInTime || "",
    checkOutTime: initialData?.checkOutTime || apiEmployee.checkOutTime || "",
    checkInLocation: initialData?.checkInLocation || apiEmployee.checkInLocation || null,
    checkOutLocation: initialData?.checkOutLocation || apiEmployee.checkOutLocation || null,
    checkInPhoto: initialData?.checkInPhoto || apiEmployee.checkInPhoto || null,
    checkOutPhoto: initialData?.checkOutPhoto || apiEmployee.checkOutPhoto || null,
    meterPhoto: initialData?.meterPhoto || apiEmployee.meterPhoto || null,
  };
  const routeCoordinates = (journey?.routeSegments ?? []).map((segment) =>
    segment.map((point) => [point.lat, point.lng] as [number, number])
  );
  const reliableAccuracyMax = 100;
  const endpointCoordinates = journey ? [
    {
      label: "Check-In",
      latitude: journey.checkIn.latitude,
      longitude: journey.checkIn.longitude,
      accuracyMeters: journey.checkIn.accuracyMeters,
      photo: journey.checkIn.photo,
    },
    {
      label: "Check-Out",
      latitude: journey.checkOut.latitude,
      longitude: journey.checkOut.longitude,
      accuracyMeters: journey.checkOut.accuracyMeters,
      photo: journey.checkOut.photo,
    },
  ].filter((endpoint) =>
    endpoint.latitude != null &&
    endpoint.longitude != null &&
    endpoint.accuracyMeters != null &&
    endpoint.accuracyMeters <= reliableAccuracyMax
  ).map((endpoint) => ({
    label: endpoint.label,
    coordinates: [endpoint.latitude!, endpoint.longitude!] as [number, number],
    accuracyMeters: endpoint.accuracyMeters,
    photo: endpoint.photo,
  })) : [];
  const journeyObservations = journey?.observations ?? [];
  const coarseObservationCount = journeyObservations.filter((point) => point.qualityStatus === "coarse").length;
  const excludedObservationCount = journeyObservations.filter((point) => point.qualityStatus === "excluded").length;
  const workingDuration = journey?.workingDurationSeconds == null
    ? null
    : `${Math.floor(journey.workingDurationSeconds / 3600)}h ${Math.floor((journey.workingDurationSeconds % 3600) / 60)}m`;

  if (!isOpen) return null;

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
        className="fixed inset-0 bg-background/80 backdrop-blur-sm z-50"
      />

      <motion.div
        initial={{ opacity: 0, y: 20, scale: 0.95 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 20, scale: 0.95 }}
        transition={{ duration: 0.3, ease: "easeOut" }}
        className="fixed inset-0 z-50 flex items-center justify-center p-4"
      >
        <div className="bg-card border border-border shadow-2xl overflow-hidden w-full max-w-4xl max-h-[90vh] flex flex-col rounded-xl" onClick={e => e.stopPropagation()}>
          {/* Header */}
          <div className="px-6 py-4 border-b border-border/50 flex items-center justify-between bg-muted/30">
            <div>
              <h2 className="text-2xl font-bold">{employee.name || "Loading..."}</h2>
              <div className="flex items-center gap-4 mt-2 text-sm text-muted-foreground">
                <span className="font-medium text-foreground">{employee.role || "Employee"}</span>
                {trackingId && (
                  <>
                    <span>&bull;</span>
                    <span className="font-mono text-xs">Shift {trackingId}</span>
                  </>
                )}
                {employee.department && (
                  <>
                    <span>&bull;</span>
                    <span>{employee.department}</span>
                  </>
                )}
                <span>&bull;</span>
                <div className="flex items-center gap-2 bg-background border px-2 py-1 rounded-md">
                  <Calendar className="w-4 h-4 text-primary" />
                  <span className="text-xs">{date}</span>
                </div>
              </div>
            </div>
            <Button variant="ghost" size="icon" onClick={onClose} className="rounded-full hover:bg-destructive/10 hover:text-destructive">
              <X className="w-5 h-5" />
            </Button>
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto p-6 bg-muted/10">
            {isDetailLoading ? (
              <div className="flex items-center justify-center h-64">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
              </div>
            ) : isAttendanceShift && isJourneyError ? (
              <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 p-5 text-sm">
                <p className="font-semibold">Could not load this shift’s journey.</p>
                <p className="mt-1 text-muted-foreground">
                  {journeyError instanceof Error ? journeyError.message : "The server did not return journey details."}
                </p>
                <Button className="mt-3" variant="outline" size="sm" onClick={() => void refetchJourney()}>
                  Retry
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                
                {/* Check In Card */}
                <Card className="border-border shadow-sm overflow-hidden">
                  <div className="bg-success/10 py-3 px-6 border-b border-success/20">
                    <h3 className="font-semibold text-success-700 flex items-center gap-2">
                      <Clock className="w-5 h-5" />
                      Check In Details
                    </h3>
                  </div>
                  <CardContent className="p-6">
                    <div className="space-y-6">
                      <div className="flex items-center justify-between">
                        <div>
                          <p className="text-sm text-muted-foreground">Time</p>
                          <p className="text-xl font-bold">{employee.checkInTime || "Not Checked In"}</p>
                        </div>
                      </div>

                      <LocationCell value={employee.checkInLocation} label="Check-in" />
                      
                      <div className="pt-4 border-t">
                        <p className="text-sm font-medium mb-3 flex items-center gap-2">
                          <ImageIcon className="w-4 h-4 text-muted-foreground" />
                          Camera Proofs
                        </p>
                        
                        <div className="flex flex-wrap gap-3">
                          {employee.checkInPhoto && (
                            <div className="flex items-center gap-2 bg-slate-50 p-2 rounded-md border border-slate-100 shadow-sm min-w-[140px]">
                              <img
                                src={employee.checkInPhoto}
                                alt="Check In"
                                className="w-10 h-10 object-cover rounded shadow-sm border border-slate-200 cursor-pointer hover:opacity-80 transition-opacity"
                                onClick={() => setFullScreenPhoto(employee.checkInPhoto)}
                              />
                              <div className="flex flex-col">
                                <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide">Check-in</span>
                                <span className="text-xs text-slate-700 font-bold flex items-center gap-1">
                                  <Clock className="w-3 h-3 text-primary/60" /> {employee.checkInTime}
                                </span>
                              </div>
                            </div>
                          )}

                          {employee.meterPhoto && (
                            <div className="flex items-center gap-2 bg-slate-50 p-2 rounded-md border border-slate-100 shadow-sm min-w-[140px]">
                              <img
                                src={employee.meterPhoto}
                                alt="Start Meter"
                                className="w-10 h-10 object-cover rounded shadow-sm border border-slate-200 cursor-pointer hover:opacity-80 transition-opacity"
                                onClick={() => setFullScreenPhoto(employee.meterPhoto)}
                              />
                              <div className="flex flex-col">
                                <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide">Start Meter</span>
                                <span className="text-xs text-slate-700 font-bold flex items-center gap-1">
                                  <Clock className="w-3 h-3 text-primary/60" /> {employee.checkInTime}
                                </span>
                              </div>
                            </div>
                          )}
                          
                          {!employee.checkInPhoto && !employee.meterPhoto && (
                            <div className="rounded-lg w-full border border-dashed border-muted-foreground/30 bg-muted/10 flex items-center justify-center h-32">
                              <p className="text-sm text-muted-foreground">No photos available</p>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>

                {/* Check Out Card */}
                <Card className="border-border shadow-sm overflow-hidden">
                  <div className="bg-warning/10 py-3 px-6 border-b border-warning/20">
                    <h3 className="font-semibold text-warning-700 flex items-center gap-2">
                      <Clock className="w-5 h-5" />
                      Check Out Details
                    </h3>
                  </div>
                  <CardContent className="p-6">
                    <div className="space-y-6">
                      <div className="flex items-center justify-between">
                        <div>
                          <p className="text-sm text-muted-foreground">Time</p>
                          <p className="text-xl font-bold">{employee.checkOutTime || "Not Checked Out"}</p>
                        </div>
                      </div>

                      <LocationCell value={employee.checkOutLocation} label="Check-out" />
                      
                      <div className="pt-4 border-t">
                        <p className="text-sm font-medium mb-3 flex items-center gap-2">
                          <ImageIcon className="w-4 h-4 text-muted-foreground" />
                          Camera Proofs
                        </p>
                        <div className="flex flex-wrap gap-3">
                          {employee.checkOutPhoto ? (
                            <div className="flex items-center gap-2 bg-slate-50 p-2 rounded-md border border-slate-100 shadow-sm min-w-[140px]">
                              <img
                                src={employee.checkOutPhoto}
                                alt="Check Out"
                                className="w-10 h-10 object-cover rounded shadow-sm border border-slate-200 cursor-pointer hover:opacity-80 transition-opacity"
                                onClick={() => setFullScreenPhoto(employee.checkOutPhoto)}
                              />
                              <div className="flex flex-col">
                                <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide">Check-out</span>
                                <span className="text-xs text-slate-700 font-bold flex items-center gap-1">
                                  <Clock className="w-3 h-3 text-primary/60" /> {employee.checkOutTime}
                                </span>
                              </div>
                            </div>
                          ) : (
                            <div className="rounded-lg w-full border border-dashed border-muted-foreground/30 bg-muted/10 flex items-center justify-center h-32">
                              <p className="text-sm text-muted-foreground">No photo available</p>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>

                <Card className="border-border shadow-sm overflow-hidden md:col-span-2">
                  <div className="bg-primary/5 py-3 px-6 border-b border-primary/10">
                    <h3 className="font-semibold text-foreground flex items-center gap-2">
                      <Navigation className="w-5 h-5 text-primary" />
                      Recorded Journey
                    </h3>
                  </div>
                  <CardContent className="p-6">
                    {isAttendanceShift && journey ? (
                      <div className="space-y-4">
                        {journey.purpose.startsWith("SYNTHETIC TEST DATA") && (
                          <div role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm font-medium text-amber-900">
                            Synthetic UI test route — generated coordinates, not real employee travel or GPS evidence.
                          </div>
                        )}
                        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                          <div className="rounded-lg border p-3">
                            <p className="text-xs text-muted-foreground">Recorded distance</p>
                            <p className="font-bold">{(journey.recordedDistanceMeters / 1000).toFixed(2)} km</p>
                          </div>
                          <div className="rounded-lg border p-3">
                            <p className="text-xs text-muted-foreground">Reliable observations</p>
                            <p className="font-bold">{journey.acceptedPointCount} / {journey.observations.length}</p>
                          </div>
                          <div className="rounded-lg border p-3">
                            <p className="text-xs text-muted-foreground">Quality</p>
                            <p className="font-bold">{journey.trackingQualityStatus.replace(/_/g, " ")}</p>
                          </div>
                          <div className="rounded-lg border p-3">
                            <p className="text-xs text-muted-foreground">Work duration</p>
                            <p className="font-bold">{workingDuration || (journey.checkOut.time ? "Not available" : "In progress")}</p>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
                          <span>{journey.routeSegments.length} continuous route segment(s)</span>
                          <span>{coarseObservationCount} coarse accuracy point(s)</span>
                          <span>{excludedObservationCount} excluded point(s)</span>
                          <span>Check-In: {formatLocalAttendanceTime(journey.checkIn.time)}</span>
                          <span>Check-Out: {journey.checkOut.time ? formatLocalAttendanceTime(journey.checkOut.time) : "Still active"}</span>
                        </div>
                        {routeCoordinates.length > 0 || endpointCoordinates.length > 0 ? (
                          <JourneyMap
                            journey={journey}
                            routeCoordinates={routeCoordinates}
                            endpointCoordinates={endpointCoordinates}
                          />
                        ) : (
                          <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
                            No accurate coordinates are available to place on the map. This does not mean the employee did not move.
                          </div>
                        )}
                        {journey.routeSegments.length > 1 && (
                          <p className="text-sm text-amber-800">
                            The route is split into {journey.routeSegments.length} segments. No line is drawn across missing or unreliable GPS periods.
                          </p>
                        )}
                        {journey.trackingGaps.length > 0 && (
                          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                            <p className="font-semibold">Location tracking gaps</p>
                            <p className="mt-1">
                              These intervals had no reliable location updates. The browser may have been closed or suspended, or location/device connectivity may have been unavailable; the exact cause and shutdown time cannot be verified.
                            </p>
                            <ul className="mt-2 space-y-1">
                              {journey.trackingGaps.map((gap) => (
                                <li key={`${gap.from}-${gap.to}`}>
                                  {new Date(gap.from).toLocaleString()} to{" "}
                                  {new Date(gap.to).toLocaleString()} (
                                  {Math.round(gap.durationSeconds / 60)} min)
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {journey.routeSegments.length === 0 && journey.observations.length > 0 && (
                          <p className="text-sm text-amber-800">
                            The recorded points did not meet the reliable-route accuracy threshold of {reliableAccuracyMax} m, so they are not connected or presented as a precise journey.
                          </p>
                        )}
                        {journey.observations.length > 0 ? (
                          <div className="overflow-x-auto rounded-lg border">
                            <div className="border-b bg-muted/40 px-3 py-2 text-sm font-medium">
                              All recorded observations ({journey.observations.length})
                            </div>
                            <div className="max-h-[360px] overflow-y-auto">
                              <table className="w-full min-w-[850px] text-xs">
                                <thead className="sticky top-0 bg-background">
                                  <tr className="border-b text-left text-muted-foreground">
                                    <th className="px-3 py-2">Acquired</th>
                                    <th className="px-3 py-2">Type</th>
                                    <th className="px-3 py-2">Coordinates</th>
                                    <th className="px-3 py-2">Accuracy</th>
                                    <th className="px-3 py-2">Quality / reason</th>
                                    <th className="px-3 py-2">Distance</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {journey.observations.map((point) => (
                                    <tr key={point.clientPointId} className="border-b last:border-0">
                                      <td className="whitespace-nowrap px-3 py-2">
                                        {new Date(point.acquiredAt).toLocaleString()}
                                        <span className="block text-[10px] text-muted-foreground">
                                          Received {new Date(point.receivedAt).toLocaleString()}
                                        </span>
                                      </td>
                                      <td className="px-3 py-2">{point.observationType}</td>
                                      <td className="whitespace-nowrap px-3 py-2 font-mono">
                                        {point.qualityStatus === "accepted" && point.accuracyMeters <= reliableAccuracyMax
                                          ? `${point.latitude.toFixed(6)}, ${point.longitude.toFixed(6)}`
                                          : "Hidden (coarse/excluded)"}
                                      </td>
                                      <td className="whitespace-nowrap px-3 py-2">
                                        ±{Math.round(point.accuracyMeters)} m
                                      </td>
                                      <td className={`px-3 py-2 ${point.qualityStatus === "accepted" ? "text-emerald-700" : "text-amber-700"}`}>
                                        {point.qualityStatus.replace(/_/g, " ")}
                                        {point.exclusionReason ? ` · ${point.exclusionReason.replace(/_/g, " ")}` : ""}
                                      </td>
                                      <td className="px-3 py-2">
                                        {point.distanceIncluded ? "Included" : "Not included"}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        ) : (
                          <p className="text-sm text-muted-foreground">No movement observations were recorded for this shift.</p>
                        )}
                      </div>
                    ) : isAttendanceShift ? (
                      <p className="text-sm text-muted-foreground">Loading exact shift journey…</p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        A normalized journey map is available for attendance shifts. This record is {initialData?.trackingType || "not identified as an attendance shift"}.
                      </p>
                    )}
                  </CardContent>
                </Card>

              </div>
            )}
          </div>
        </div>
      </motion.div>
      
      {/* Full Screen Photo Portal */}
      {fullScreenPhoto && typeof window !== 'undefined' && createPortal(
        <div className="fixed inset-0 z-[10000] bg-black/90 flex items-center justify-center backdrop-blur-sm" onClick={() => setFullScreenPhoto(null)}>
          <button className="absolute top-4 right-4 p-2 text-white hover:bg-white/20 rounded-full transition-colors" onClick={() => setFullScreenPhoto(null)}>
            <X className="w-8 h-8" />
          </button>
          <img src={fullScreenPhoto} alt="Full Screen" className="max-w-[95vw] max-h-[95vh] object-contain shadow-2xl" />
        </div>,
        document.body
      )}
    </AnimatePresence>
  );
}
