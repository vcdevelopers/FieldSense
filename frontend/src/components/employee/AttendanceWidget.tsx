import React, { useState, useRef, useEffect, useMemo, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Camera, MapPin, CheckCircle2, Clock, X, Navigation, Image as ImageIcon, ChevronLeft, AlertTriangle, SwitchCamera } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useMasterData } from '@/contexts/MasterDataContext';
import {
  ActiveAttendanceShiftResponse,
  AttendanceEntry,
  AttendanceLifecycleResponse,
  PortalEmployee as Employee,
} from '@/data/sharedTypes';
import { RegularizationDrawer } from './RegularizationDrawer';
import { toast } from 'sonner';
import { format } from 'date-fns';
import {
  formatLocalAttendanceTime,
  getAttendanceElapsedMilliseconds,
} from '@/lib/attendanceTime';
import { useTransparentLogo } from '@/hooks/useTransparentLogo';
import { useGeolocation } from '@/hooks/useGeolocation';
import api from '@/lib/api';
import {
  AttendanceLifecycleOperation,
  PendingAttendanceRequest,
  clearPendingAttendanceRequest,
  readPendingAttendanceRequest,
  savePendingAttendanceRequest,
} from '@/lib/attendanceLifecycle';
import {
  GpsLocation,
  GpsPolicy,
  getGpsLocationFailure,
  gpsEventPayload,
  isGpsLocationFresh,
  parseGpsPolicy,
  reverseGeocodeLocation,
} from '@/lib/attendanceGps';
import { renderAttendanceProof } from '@/lib/attendanceProof';
import {
  useCamera,
  shouldMirrorCamera,
  isVideoElementReadyForCapture,
  hasLiveVideoTrack,
} from '@/hooks/useCamera';
import {
  AttendanceTrackingProvider,
  TrackingStatus,
} from '@/lib/attendanceTracking';

function getApiErrorMessage(error: unknown, fallback: string): string {
  const responseData = (
    error as { response?: { data?: unknown } }
  )?.response?.data;
  if (typeof responseData === "string" && responseData.trim()) return responseData;
  if (responseData && typeof responseData === "object") {
    const data = responseData as Record<string, unknown>;
    for (const key of ["detail", "error"]) {
      const message = data[key];
      if (typeof message === "string" && message) return message;
    }
    for (const [field, value] of Object.entries(data)) {
      if (typeof value === "string") return `${field}: ${value}`;
      if (Array.isArray(value) && value.every((item) => typeof item === "string")) {
        return `${field}: ${value.join(" ")}`;
      }
    }
  }
  return fallback;
}

const WorkTimer = ({ checkInTime, checkOutTime }: { checkInTime?: string | null, checkOutTime?: string | null }) => {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!checkInTime) return;
    if (checkOutTime) {
      setElapsed(getAttendanceElapsedMilliseconds(checkInTime, checkOutTime));
      return;
    }

    const updateTimer = () => {
      setElapsed(getAttendanceElapsedMilliseconds(checkInTime));
    };
    
    updateTimer();
    const interval = setInterval(updateTimer, 1000);
    return () => clearInterval(interval);
  }, [checkInTime, checkOutTime]);

  if (!checkInTime) return null;

  const hours = Math.floor(elapsed / 3600000);
  const minutes = Math.floor((elapsed % 3600000) / 60000);
  const seconds = Math.floor((elapsed % 60000) / 1000);

  return (
    <div className="font-mono text-xl font-bold text-primary tabular-nums tracking-tight mt-1 flex items-center gap-2 bg-primary/5 p-2 rounded-lg w-fit border border-primary/10">
      <Clock className="w-5 h-5 text-primary/70" />
      {hours.toString().padStart(2, '0')}:{minutes.toString().padStart(2, '0')}:{seconds.toString().padStart(2, '0')}
      <span className="text-xs font-medium text-primary/60 uppercase tracking-wider ml-1">worked</span>
    </div>
  );
};

export function AttendanceWidget() {
  const { employees, attendanceEntries, setAttendanceEntries, setTrackingEntries, isLoading } = useMasterData();
  const userId = sessionStorage.getItem("userId") || "";
  const employeeId = sessionStorage.getItem("employeeId") || "";
  
  const currentEmployee = useMemo(() => employees.find(e => e.id === userId), [employees, userId]);
  const [businessDate, setBusinessDate] = useState("");
  const [activeShift, setActiveShift] = useState<ActiveAttendanceShiftResponse | null>(null);
  const [isLifecycleLoading, setIsLifecycleLoading] = useState(true);
  const [lifecycleError, setLifecycleError] = useState<string | null>(null);
  const [trackingStatus, setTrackingStatus] = useState<TrackingStatus>({
    active: false,
    gpsAvailable: true,
    reducedAccuracy: false,
    offline: typeof navigator !== "undefined" ? !navigator.onLine : false,
    synchronizing: false,
    synchronizationFailed: false,
    lastSuccessfulSyncAt: null,
    pendingObservationCount: 0,
    pendingPermanentRejections: 0,
  });
  const trackingProviderRef = useRef<AttendanceTrackingProvider>(
    new AttendanceTrackingProvider((status) => setTrackingStatus(status))
  );

  // Find today's latest attendance entry for this user
  const todayEntry = useMemo(() => {
    if (!businessDate) return undefined;
    const todayEntries = attendanceEntries.filter(
      entry => (entry.employeeCode === employeeId || entry.employeeCode === userId || entry.employeeName === currentEmployee?.fullName) && entry.date === businessDate
    );
    
    if (todayEntries.length === 0) return undefined;
    
    // Sort by checkInTime descending (newest first) to get the most recent session
    return todayEntries.sort((a, b) => {
      const timeA = a.actualCheckIn || "";
      const timeB = b.actualCheckIn || "";
      return timeB.localeCompare(timeA);
    })[0];
  }, [attendanceEntries, employeeId, userId, currentEmployee, businessDate]);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isRegularizationOpen, setIsRegularizationOpen] = useState(false);
  const [mode, setMode] = useState<"checkIn" | "checkOut">("checkIn");
  const [photoData, setPhotoData] = useState<string | null>(null);
  const logoSrc = useTransparentLogo();
  const [gpsPolicy, setGpsPolicy] = useState<GpsPolicy | null>(null);
  const [isPolicyLoading, setIsPolicyLoading] = useState(false);
  const [policyError, setPolicyError] = useState<string | null>(null);
  const [locationAddress, setLocationAddress] = useState("");
  const [isCapturingPhoto, setIsCapturingPhoto] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const locationRequestIdRef = useRef(0);
  const locationAddressRef = useRef("");
  const originalPhotoRef = useRef<string | null>(null);
  const photoCapturedAtRef = useRef<Date | null>(null);
  const photoScaleRef = useRef(1);
  const {
    status: geolocationStatus,
    location: gpsLocation,
    errorMessage: geolocationError,
    acquire: acquireLocation,
    cancel: cancelLocation,
  } = useGeolocation();
  const locationData = gpsLocation
    ? { ...gpsLocation, address: locationAddress }
    : null;
  const isLocating = geolocationStatus === "requesting" || isPolicyLoading;
  const gpsFailure =
    gpsLocation && gpsPolicy ? getGpsLocationFailure(gpsLocation, gpsPolicy) : null;
  const gpsIsUsable =
    !!gpsLocation && !!gpsPolicy && isGpsLocationFresh(gpsLocation, gpsPolicy);
  const gpsAccuracyLabel = (accuracy: number) => {
    if (accuracy <= (gpsPolicy?.preferred_accuracy_meters ?? 50)) return "";
    const maxAccuracy = gpsPolicy?.max_accuracy_meters;
    return maxAccuracy == null
      ? " (coarse estimate accepted)"
      : ` (accepted up to ${maxAccuracy} m)`;
  };
  
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const {
    videoRef,
    stream,
    facingMode,
    isInitializing: isCameraInitializing,
    isReady: isCameraReady,
    canSwitchCamera,
    error: cameraError,
    startCamera,
    stopCamera,
    switchCamera,
  } = useCamera({
    defaultFacingMode: "user",
    onError: (msg) => toast.error(msg),
  });

  const isTimeInFuture = (timeStr: string) => {
    if (!timeStr) return false;
    let timeMs = 0;
    if (timeStr.includes(':') && !timeStr.includes('T')) {
      const now = new Date();
      const [hours, minutes] = timeStr.split(':');
      now.setHours(parseInt(hours, 10), parseInt(minutes, 10), 0, 0);
      timeMs = now.getTime();
    } else {
      timeMs = new Date(timeStr).getTime();
    }
    return timeMs > Date.now();
  };

  const isCheckedIn = !!activeShift?.active && !!activeShift.tracking;
  const isCheckedOut = !isCheckedIn && !!todayEntry?.actualCheckOut && !isTimeInFuture(todayEntry.actualCheckOut);

  const applyLifecycleState = useCallback((state: ActiveAttendanceShiftResponse) => {
    setActiveShift(state);
    setBusinessDate(state.businessDate);
    const attendance = state.attendance;
    const tracking = state.tracking;
    const operation = state.operation;
    if (attendance) {
      setAttendanceEntries(previous => [
        attendance,
        ...previous.filter(entry => entry.id !== attendance.id),
      ]);
    }
    if (tracking) {
      setTrackingEntries(previous => [
        tracking,
        ...previous.filter(entry => entry.id !== tracking.id),
      ]);
    }
    if (operation) {
      setAttendanceEntries(previous => [
        operation.attendance,
        ...previous.filter(entry => entry.id !== operation.attendance.id),
      ]);
      setTrackingEntries(previous => [
        operation.tracking,
        ...previous.filter(entry => entry.id !== operation.tracking.id),
      ]);
      clearPendingAttendanceRequest(
        sessionStorage,
        userId,
        operation.operation
      );
    }
  }, [setAttendanceEntries, setTrackingEntries, userId]);

  const fetchLifecycleState = useCallback(async (idempotencyKey?: string) => {
    const query = idempotencyKey
      ? `?idempotencyKey=${encodeURIComponent(idempotencyKey)}`
      : "";
    const response = await api.get<ActiveAttendanceShiftResponse>(
      `/api/ops/attendance/active-shift/${query}`
    );
    return response.data;
  }, []);

  const applyLifecycleResponse = useCallback((
    result: Pick<AttendanceLifecycleResponse, "attendance" | "tracking">,
    operation: AttendanceLifecycleOperation,
  ) => {
    setAttendanceEntries(previous => [
      result.attendance,
      ...previous.filter(entry => entry.id !== result.attendance.id),
    ]);
    setTrackingEntries(previous => [
      result.tracking,
      ...previous.filter(entry => entry.id !== result.tracking.id),
    ]);
    setActiveShift(previous => ({
      businessDate: previous?.businessDate || result.attendance.date,
      businessTimezone: previous?.businessTimezone || "UTC",
      active: operation === "check_in",
      attendance: result.attendance,
      tracking: result.tracking,
      operation: null,
    }));
    clearPendingAttendanceRequest(sessionStorage, userId, operation);
    setLifecycleError(null);
    if (operation === "check_out") {
      void trackingProviderRef.current.stop();
    }
  }, [setAttendanceEntries, setTrackingEntries, userId]);

  useEffect(() => {
    let cancelled = false;
    setIsLifecycleLoading(true);
    setLifecycleError(null);
    const loadLifecycleState = async () => {
      try {
        const pendingCheckIn = readPendingAttendanceRequest(sessionStorage, userId, "check_in");
        const pendingCheckOut = readPendingAttendanceRequest(sessionStorage, userId, "check_out");
        const pending = pendingCheckOut || pendingCheckIn;
        const state = await fetchLifecycleState(pending?.idempotencyKey);
        if (cancelled) return;
        applyLifecycleState(state);
        if (!state.operation && state.active && pendingCheckIn) {
          clearPendingAttendanceRequest(sessionStorage, userId, "check_in");
        }
        if (!state.operation && !state.active && pendingCheckOut) {
          clearPendingAttendanceRequest(sessionStorage, userId, "check_out");
        }
      } catch (error) {
        if (cancelled) return;
        const message = getApiErrorMessage(
          error,
          "Could not verify the active attendance shift. Retry before checking in or out."
        );
        setLifecycleError(message);
        toast.error(message);
      } finally {
        if (!cancelled) setIsLifecycleLoading(false);
      }
    };
    void loadLifecycleState();
    return () => {
      cancelled = true;
    };
  }, [applyLifecycleState, fetchLifecycleState, userId]);

  useEffect(() => {
    const provider = trackingProviderRef.current;
    if (!activeShift?.active || !activeShift.tracking) {
      void provider.stop();
      return;
    }
    const organizationId = sessionStorage.getItem("organizationId") || "";
    if (!userId || !organizationId) {
      void provider.stop();
      return;
    }
    let cancelled = false;
    const startTracking = async () => {
      try {
        const response = await api.get("/api/ops/attendance/gps-policy/");
        const policy = parseGpsPolicy(response.data);
        if (cancelled) return;
        await provider.start({
          accountId: userId,
          organizationId,
          shiftId: activeShift.tracking!.id,
        }, policy, activeShift.tracking!.lastLocationAcquiredAt);
      } catch (error) {
        setTrackingStatus(previous => ({
          ...previous,
          active: false,
          gpsAvailable: false,
          message: error instanceof Error ? error.message : "Could not start attendance tracking.",
        }));
      }
    };
    void startTracking();
    return () => {
      cancelled = true;
    };
  }, [activeShift?.active, activeShift?.tracking?.id, userId]);

  useEffect(() => () => {
    void trackingProviderRef.current.stop();
  }, [userId]);

  useEffect(() => {
    if (!isModalOpen) {
      stopCamera();
      locationRequestIdRef.current += 1;
      cancelLocation();
    }
  }, [isModalOpen, stopCamera, cancelLocation]);

  // Only show if attendance is required
  if (!currentEmployee?.attendanceRequired) {
    return null;
  }

  if (isLoading || isLifecycleLoading) {
    return (
      <div className="bg-card/60 backdrop-blur-md border border-border/50 rounded-2xl p-6 flex flex-col md:flex-row items-center justify-between gap-4 animate-pulse">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-muted flex items-center justify-center"></div>
          <div className="space-y-2">
            <div className="h-5 bg-muted rounded w-32"></div>
            <div className="h-4 bg-muted rounded w-48"></div>
          </div>
        </div>
        <div className="h-10 bg-muted rounded-md w-full md:w-32 mt-4 md:mt-0"></div>
      </div>
    );
  }

  const loadGpsPolicy = async (): Promise<GpsPolicy | null> => {
    setIsPolicyLoading(true);
    setPolicyError(null);
    try {
      const response = await api.get("/api/ops/attendance/gps-policy/");
      const policy = parseGpsPolicy(response.data);
      setGpsPolicy(policy);
      return policy;
    } catch (error) {
      const message = getApiErrorMessage(error, "Could not load attendance GPS settings.");
      setPolicyError(message);
      toast.error(message);
      return null;
    } finally {
      setIsPolicyLoading(false);
    }
  };

  const getLocation = async (policyOverride?: GpsPolicy): Promise<GpsLocation | null> => {
    const policy = policyOverride ?? gpsPolicy ?? await loadGpsPolicy();
    if (!policy) return null;

    const requestId = ++locationRequestIdRef.current;
    locationAddressRef.current = "";
    setLocationAddress("");
    try {
      const location = await acquireLocation(policy);
      if (requestId !== locationRequestIdRef.current) return null;
      const coordinates = `${location.lat.toFixed(4)}, ${location.lng.toFixed(4)}`;
      locationAddressRef.current = coordinates;
      setLocationAddress(coordinates);
      void reverseGeocodeLocation(location).then((address) => {
        if (requestId === locationRequestIdRef.current) {
          locationAddressRef.current = address;
          setLocationAddress(address);
        }
      });
      return location;
    } catch (error) {
      if (requestId === locationRequestIdRef.current) {
        const message =
          error instanceof Error ? error.message : "We couldn't obtain your location. Retry.";
        if (message !== "Location request was cancelled.") toast.error(message);
      }
      return null;
    }
  };

  const openAttendanceModal = async (nextMode: "checkIn" | "checkOut") => {
    locationRequestIdRef.current += 1;
    cancelLocation();
    setMode(nextMode);
    setPhotoData(null);
    originalPhotoRef.current = null;
    photoCapturedAtRef.current = null;
    locationAddressRef.current = "";
    setLocationAddress("");
    setPolicyError(null);
    setIsModalOpen(true);
    void startCamera("user");
    const policy = await loadGpsPolicy();
    if (policy) await getLocation(policy);
  };

  const openCheckInModal = () => {
    void openAttendanceModal("checkIn");
  };

  const openCheckOutModal = () => {
    void openAttendanceModal("checkOut");
  };

  const closeAttendanceModal = () => {
    locationRequestIdRef.current += 1;
    cancelLocation();
    locationAddressRef.current = "";
    stopCamera();
    setIsModalOpen(false);
  };

  const capturePhoto = async () => {
    if (videoRef.current && canvasRef.current) {
      const video = videoRef.current;
      const canvas = canvasRef.current;
      
      if (
        !gpsLocation ||
        !gpsPolicy ||
        !isGpsLocationFresh(gpsLocation, gpsPolicy)
      ) {
        toast.error(gpsFailure?.message || "A fresh, accurate location is required before taking attendance proof.");
        if (gpsPolicy) void getLocation(gpsPolicy);
        return;
      }
      if (!isCameraReady || !hasLiveVideoTrack(stream) || !isVideoElementReadyForCapture(video)) {
        toast.error("Camera is still initializing, please wait.");
        return;
      }
      
      const containerWidth = video.clientWidth > 100 ? video.clientWidth : (window.innerWidth > 0 ? window.innerWidth : 375);
      const containerHeight = video.clientHeight > 100 ? video.clientHeight : (window.innerHeight > 0 ? window.innerHeight : 812);
      const dpr = window.devicePixelRatio || 2;
      
      // Canvas must be physical device pixels for crisp text rendering
      canvas.width = containerWidth * dpr;
      canvas.height = containerHeight * dpr;
      
      const targetRatio = containerWidth / containerHeight;
      const videoRatio = video.videoWidth / video.videoHeight;

      let sWidth = video.videoWidth;
      let sHeight = video.videoHeight;
      let sx = 0;
      let sy = 0;

      if (videoRatio > targetRatio) {
        sWidth = video.videoHeight * targetRatio;
        sx = (video.videoWidth - sWidth) / 2;
      } else {
        sHeight = video.videoWidth / targetRatio;
        sy = (video.videoHeight - sHeight) / 2;
      }

      const ctx = canvas.getContext('2d');
      if (ctx) {
        if (shouldMirrorCamera(facingMode)) {
          ctx.translate(canvas.width, 0);
          ctx.scale(-1, 1);
        }
        ctx.drawImage(video, sx, sy, sWidth, sHeight, 0, 0, canvas.width, canvas.height);
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        const originalPhoto = canvas.toDataURL("image/jpeg", 0.8);
        const capturedAt = new Date();
        originalPhotoRef.current = originalPhoto;
        photoCapturedAtRef.current = capturedAt;
        photoScaleRef.current = dpr;
        setIsCapturingPhoto(true);
        try {
          const proof = await renderAttendanceProof(
            canvas,
            originalPhoto,
            capturedAt,
            gpsLocation,
            locationAddressRef.current,
            dpr,
            mode
          );
          setPhotoData(proof);
          stopCamera();
        } catch (error) {
          toast.error(
            error instanceof Error ? error.message : "Could not prepare the attendance photo."
          );
        } finally {
          setIsCapturingPhoto(false);
        }
      }
    }
  };

  const retakePhoto = () => {
    setPhotoData(null);
    originalPhotoRef.current = null;
    photoCapturedAtRef.current = null;
    void startCamera(facingMode);
    if (!gpsIsUsable && gpsPolicy) void getLocation(gpsPolicy);
  };

  const handleSubmit = async () => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    try {
      if (isLifecycleLoading || lifecycleError) {
        toast.error(lifecycleError || "Attendance status is still being verified.");
        return;
      }
      const operation: AttendanceLifecycleOperation =
        mode === "checkIn" ? "check_in" : "check_out";
      const endpoint = mode === "checkIn"
        ? "/api/ops/attendance/check-in/"
        : "/api/ops/attendance/check-out/";
      const pending = readPendingAttendanceRequest(sessionStorage, userId, operation);
      if (pending) {
        const state = await fetchLifecycleState(pending.idempotencyKey);
        applyLifecycleState(state);
        if (state.operation) {
          applyLifecycleResponse(state.operation, state.operation.operation);
          closeAttendanceModal();
          toast.success(mode === "checkIn" ? "Checked in successfully!" : "Checked out successfully!");
          return;
        }
        if (mode === "checkIn" && state.active) {
          clearPendingAttendanceRequest(sessionStorage, userId, operation);
          closeAttendanceModal();
          toast.success("An active attendance shift was recovered.");
          return;
        }
        if (mode === "checkOut" && !state.active) {
          clearPendingAttendanceRequest(sessionStorage, userId, operation);
          setLifecycleError("No active attendance shift was found. Refresh and try again.");
          toast.error("No active attendance shift was found. Refresh and try again.");
          return;
        }
        const replay = (
          await api.post<AttendanceLifecycleResponse>(endpoint, pending.payload)
        ).data;
        applyLifecycleResponse(replay, operation);
        closeAttendanceModal();
        toast.success(mode === "checkIn" ? "Checked in successfully!" : "Checked out successfully!");
        return;
      }

      if (!currentEmployee) {
        toast.error("Your employee account could not be verified. Reload and try again.");
        return;
      }
      if (
        mode === "checkIn" &&
        (!navigator.geolocation ||
          typeof navigator.geolocation.watchPosition !== "function" ||
          typeof navigator.geolocation.clearWatch !== "function")
      ) {
        toast.error("This browser cannot run continuous location tracking. Check-In is unavailable.");
        return;
      }
      if (mode === "checkOut" && (!activeShift?.attendance || !activeShift.tracking)) {
        toast.error("No active attendance shift was found. Refresh and try again.");
        return;
      }
      if (mode === "checkOut") {
        if (!navigator.onLine) {
          toast.error("Check-Out requires reconnection. Pending tracking observations were preserved.");
          setTrackingStatus(previous => ({
            ...previous,
            offline: true,
            synchronizationFailed: true,
            message: "Check-Out requires reconnection.",
          }));
          return;
        }
        trackingProviderRef.current.pause();
        const synchronized = await trackingProviderRef.current.synchronize();
        if (!synchronized) {
          toast.error("Tracking observations could not be confirmed. Reconnect and retry Check-Out.");
          await trackingProviderRef.current.resume();
          return;
        }
      }
      if (!photoData) {
        toast.error("Please capture a photo for proof.");
        return;
      }

      const policy = gpsPolicy || await loadGpsPolicy();
      if (!policy) return;

      let location =
        gpsLocation && isGpsLocationFresh(gpsLocation, policy) ? gpsLocation : null;
      if (!location) location = await getLocation(policy);
      if (!location) return;

      const originalPhoto = originalPhotoRef.current;
      const capturedAt = photoCapturedAtRef.current;
      const canvas = canvasRef.current;
      if (!originalPhoto || !capturedAt || !canvas) {
        toast.error("The captured attendance photo is no longer available. Retake it and try again.");
        return;
      }

      let proof = await renderAttendanceProof(
        canvas,
        originalPhoto,
        capturedAt,
        location,
        locationAddressRef.current || `${location.lat.toFixed(4)}, ${location.lng.toFixed(4)}`,
        photoScaleRef.current,
        mode
      );
      if (!isGpsLocationFresh(location, policy)) {
        const refreshedLocation = await getLocation(policy);
        if (!refreshedLocation) return;
        location = refreshedLocation;
        proof = await renderAttendanceProof(
          canvas,
          originalPhoto,
          capturedAt,
          location,
          locationAddressRef.current || `${location.lat.toFixed(4)}, ${location.lng.toFixed(4)}`,
          photoScaleRef.current,
          mode
        );
        if (!isGpsLocationFresh(location, policy)) {
          toast.error("Location expired before submission. Retry to acquire a fresh location.");
          return;
        }
      }
      setPhotoData(proof);

      const idempotencyKey = crypto.randomUUID();
      const requestPayload = mode === "checkIn"
        ? {
            idempotencyKey,
            checkInPhoto: proof,
            ...gpsEventPayload(location, "checkIn"),
          }
        : {
            idempotencyKey,
            checkOutPhoto: proof,
            ...gpsEventPayload(location, "checkOut"),
          };
      const pendingRequest: PendingAttendanceRequest = {
        idempotencyKey,
        payload: requestPayload,
      };
      try {
        savePendingAttendanceRequest(sessionStorage, userId, operation, pendingRequest);
      } catch {
        throw new Error("This browser could not preserve safe retry data. Attendance was not submitted.");
      }
      const result = (
        await api.post<AttendanceLifecycleResponse>(endpoint, requestPayload)
      ).data;
      applyLifecycleResponse(result, operation);
      closeAttendanceModal();
      toast.success(mode === "checkIn" ? "Checked in successfully!" : "Checked out successfully!");
    } catch (error) {
      if (mode === "checkOut" && activeShift?.active) {
        trackingProviderRef.current.resume();
      }
      const responseStatus = (
        error as { response?: { status?: number } }
      )?.response?.status;
      if (responseStatus && responseStatus >= 400 && responseStatus < 500 && responseStatus !== 409) {
        clearPendingAttendanceRequest(
          sessionStorage,
          userId,
          mode === "checkIn" ? "check_in" : "check_out"
        );
      }
      toast.error(getApiErrorMessage(error, "Attendance could not be submitted. Retry when ready."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <>
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="bg-card/60 backdrop-blur-md border border-border/50 rounded-2xl p-6 flex flex-col md:flex-row items-center justify-between gap-4"
      >
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center text-primary">
            <Clock className="w-6 h-6" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-lg font-semibold">Daily Attendance</h3>
              {todayEntry?.isRegularized && (
                <Badge variant="secondary" className="bg-orange-100 text-orange-700 hover:bg-orange-200 text-[10px] px-1.5 py-0 h-4">
                  Regularized
                </Badge>
              )}
            </div>
            <p className="text-sm text-muted-foreground">
              {lifecycleError
                ? lifecycleError
                : isLoading || isLifecycleLoading
                ? "Loading attendance status..." 
                : isCheckedOut 
                ? `Last shift checked out at ${todayEntry?.actualCheckOut}.`
                : isCheckedIn 
                  ? `Checked in at ${formatLocalAttendanceTime(activeShift?.tracking?.checkInTime) || activeShift?.attendance?.actualCheckIn}. Ready to wrap up?`
                  : "Please check in to start your day."}
            </p>
            {!lifecycleError && isCheckedIn && (
              <WorkTimer 
                checkInTime={activeShift?.tracking?.checkInTime}
                checkOutTime={null}
              />
            )}
            {isCheckedIn && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge
                  variant="secondary"
                  className={trackingStatus.active
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-slate-100 text-slate-600"}
                >
                  {trackingStatus.active ? "Tracking active" : "Tracking paused"}
                </Badge>
                {trackingStatus.offline && <span>Offline</span>}
                {!trackingStatus.gpsAvailable && <span>GPS unavailable</span>}
                {trackingStatus.reducedAccuracy && <span>Reduced GPS accuracy</span>}
                {trackingStatus.synchronizing && <span>Synchronizing</span>}
                {trackingStatus.synchronizationFailed && <span>Synchronization failed</span>}
                {trackingStatus.message && (
                  <span className="basis-full text-amber-700">{trackingStatus.message}</span>
                )}
                {trackingStatus.pendingObservationCount > 0 && (
                  <span>{trackingStatus.pendingObservationCount} pending observations</span>
                )}
                {trackingStatus.pendingPermanentRejections > 0 && (
                  <span>{trackingStatus.pendingPermanentRejections} rejected/expired</span>
                )}
                {trackingStatus.lastSuccessfulSyncAt && (
                  <span>
                    Last sync {new Date(trackingStatus.lastSuccessfulSyncAt).toLocaleTimeString()}
                  </span>
                )}
                {(trackingStatus.offline || trackingStatus.synchronizationFailed) && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2"
                    onClick={() => void trackingProviderRef.current.synchronize()}
                  >
                    Retry
                  </Button>
                )}
              </div>
            )}
            {isCheckedIn && (
              <p className="mt-2 text-[11px] text-muted-foreground">
                Location is mandatory during an active shift and is sampled about every 5 minutes while this browser page is running. Closing or suspending the browser can create a tracking gap; tracking resumes when the app is reopened.
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-center gap-3 w-full md:w-auto mt-4 md:mt-0">
          {isLoading || isLifecycleLoading ? (
            <div className="w-full sm:w-28 h-10 rounded-xl bg-muted animate-pulse"></div>
          ) : (
            <>
              {!isCheckedIn && (
                <Button
                  onClick={openCheckInModal}
                  disabled={!!lifecycleError}
                  className="w-full sm:w-auto bg-primary text-primary-foreground"
                >
                  <Camera className="w-4 h-4 mr-2 shrink-0" />
                  <span className="whitespace-nowrap">Check In</span>
                </Button>
              )}
              {isCheckedIn && (
                <Button
                  onClick={openCheckOutModal}
                  disabled={!!lifecycleError}
                  variant="outline"
                  className="w-full sm:w-auto border-primary text-primary hover:bg-primary/5"
                >
                  <Camera className="w-4 h-4 mr-2 shrink-0" />
                  <span className="whitespace-nowrap">Check Out</span>
                </Button>
              )}
            </>
          )}
          <Button 
            size="lg" 
            variant="secondary" 
            onClick={() => setIsRegularizationOpen(true)} 
            className="w-full sm:w-auto bg-slate-100 hover:bg-slate-200 text-slate-700"
          >
            Regularize
          </Button>
        </div>
      </motion.div>

      {/* Check In / Out Modal */}
      {isModalOpen && typeof window !== 'undefined' && createPortal(
          <div className="fixed inset-0 z-[9999] bg-black flex flex-col m-0 p-0 overflow-hidden">
            {/* Header */}
            <div className="h-14 bg-primary flex items-center justify-between px-4 shrink-0 text-primary-foreground z-10 relative pt-safe border-b border-white/10 shadow-sm">
              <div className="flex items-center gap-4">
                <button
                  type="button"
                  aria-label="Close camera"
                  onClick={closeAttendanceModal}
                  disabled={isSubmitting}
                  className="p-2 -ml-2 rounded-full hover:bg-white/10 transition-colors disabled:opacity-40"
                >
                  <ChevronLeft className="w-6 h-6" />
                </button>
                <span className="font-medium text-lg tracking-tight">Camera</span>
              </div>
              {!photoData && (
                <button
                  type="button"
                  aria-label={facingMode === "user" ? "Switch to rear camera" : "Switch to front camera"}
                  title={
                    !canSwitchCamera
                      ? "Only one camera detected"
                      : facingMode === "user"
                      ? "Switch to rear camera"
                      : "Switch to front camera"
                  }
                  disabled={isCameraInitializing || !canSwitchCamera}
                  onClick={() => switchCamera()}
                  className="p-2 rounded-full hover:bg-white/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5 text-xs font-medium"
                >
                  <SwitchCamera className="w-5 h-5" />
                  <span className="hidden sm:inline">{facingMode === "user" ? "Front" : "Back"}</span>
                </button>
              )}
            </div>
            
            {/* Camera Area */}
            <div className="flex-1 relative bg-black flex flex-col overflow-hidden">
              {!photoData ? (
                <>
                  <video 
                    ref={videoRef} 
                    autoPlay 
                    playsInline 
                    muted 
                    className={`absolute inset-0 w-full h-full object-cover ${shouldMirrorCamera(facingMode) ? '-scale-x-100' : ''}`}
                  />
                  {(!stream || !isCameraReady || cameraError) && (
                    <div className="absolute inset-0 flex flex-col items-center justify-center text-white/50 bg-black/80 z-20">
                      {cameraError ? (
                        <>
                          <AlertTriangle className="w-8 h-8 mb-2 text-red-500" />
                          <span className="text-sm px-6 text-center text-red-400">{cameraError}</span>
                          <Button variant="outline" size="sm" onClick={() => startCamera(facingMode)} className="mt-4 border-white/20 text-white hover:bg-white/10">Retry</Button>
                        </>
                      ) : (
                        <>
                          <Camera className="w-8 h-8 mb-2 animate-pulse" />
                          <span className="text-sm">{isCameraInitializing ? "Initializing camera..." : "Preparing camera frame..."}</span>
                        </>
                      )}
                    </div>
                  )}
                  {/* Live Watermark Overlay (Only visible before capturing) */}
                  {logoSrc && (
                    <img 
                      src={logoSrc} 
                      alt="Logo" 
                      className="absolute top-4 right-4 h-20 w-auto object-contain z-10 pointer-events-none"
                      onError={(e) => e.currentTarget.style.display = 'none'}
                    />
                  )}
                  <div className="absolute bottom-56 left-4 right-4 flex flex-col items-start gap-3 z-10">
                    <div className="flex items-center gap-2 bg-black/50 backdrop-blur-md px-1.5 py-1.5 rounded-lg border border-white/10 shadow-lg">
                      <div className="bg-blue-600 px-2 py-0.5 rounded text-white font-bold text-[11px] tracking-wide">
                        {mode === "checkIn" ? "CLOCK IN" : "CLOCK OUT"}
                      </div>
                      <div className="font-semibold text-sm text-white pr-2">
                        {format(new Date(), "hh:mm a")}
                      </div>
                    </div>
                    
                    <div className="flex flex-col pl-3 border-l-[3px] border-blue-600">
                      <span className="font-medium text-[15px] text-white drop-shadow-md">
                        {format(new Date(), "EEE, MMM dd, yyyy")}
                      </span>
                      <span className="text-[13px] text-white/90 drop-shadow-md line-clamp-2 mt-0.5">
                        {locationData?.address || (isLocating ? "Getting your location..." : "Location required")}
                      </span>
                      {locationData && (
                        <span className="text-xs text-white/80">
                          Accuracy ±{Math.round(locationData.accuracy)} m
                          {gpsAccuracyLabel(locationData.accuracy)}
                        </span>
                      )}
                    </div>
                    {(geolocationError || gpsFailure?.message || policyError) && (
                      <p role="alert" className="max-w-full text-xs text-red-200">
                        {geolocationError || gpsFailure?.message || policyError}
                      </p>
                    )}
                    {!gpsPolicy && !isPolicyLoading && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          void loadGpsPolicy().then((policy) => policy && getLocation(policy));
                        }}
                        className="pointer-events-auto text-white hover:bg-white/20"
                      >
                        Retry GPS setup
                      </Button>
                    )}
                    {gpsPolicy && !gpsIsUsable && !isLocating && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => void getLocation(gpsPolicy)}
                        className="pointer-events-auto text-white hover:bg-white/20"
                      >
                        Retry location
                      </Button>
                    )}
                  </div>
                  
                  {/* Capture Button Overlay */}
                  <div className="absolute bottom-8 left-0 right-0 flex justify-center z-10">
                     <button
                       type="button"
                       aria-label="Capture photo"
                       onClick={capturePhoto}
                       disabled={!stream || !isCameraReady || isCameraInitializing || !!cameraError || !gpsIsUsable || isLocating || isCapturingPhoto}
                       className="w-16 h-16 rounded-full border-2 border-white bg-transparent flex items-center justify-center hover:bg-white/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                     >
                       <div className="w-12 h-12 bg-white/30 rounded-full flex items-center justify-center backdrop-blur-sm">
                         <Camera className="w-6 h-6 text-white" />
                       </div>
                     </button>
                  </div>
                </>
              ) : (
                <>
                  <img src={photoData} alt="Proof" className="absolute inset-0 w-full h-full object-cover" />
                  <button
                    onClick={retakePhoto}
                    disabled={isSubmitting}
                    aria-label="Retake attendance photo"
                    className="absolute top-4 left-4 p-2 bg-black/50 backdrop-blur-md rounded-full text-white hover:bg-black/70 z-50 disabled:opacity-40"
                  >
                    <X className="w-5 h-5" />
                  </button>
                  
                  {/* Submit Overlay */}
                  <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/90 via-black/50 to-transparent p-6 pt-24 z-10">
                    <div className="bg-white/10 backdrop-blur-md rounded-xl p-3 mb-4 flex items-center gap-3 text-white border border-white/20">
                      <div className={`p-2 rounded-lg ${gpsIsUsable ? 'bg-success/20 text-green-400' : 'bg-warning/20 text-yellow-400'}`}>
                        {isLocating ? <Navigation className="w-4 h-4 animate-spin" /> : <MapPin className="w-4 h-4" />}
                      </div>
                      <div className="text-sm flex-1" aria-live="polite">
                        <p className="font-medium">
                          {gpsIsUsable ? "Location acquired" : isLocating ? "Getting location..." : "A valid location is required"}
                        </p>
                        {locationData && (
                          <p className="text-xs text-white/80 line-clamp-2" title={locationData.address || `${locationData.lat.toFixed(4)}, ${locationData.lng.toFixed(4)}`}>
                            {locationData.address || `${locationData.lat.toFixed(4)}, ${locationData.lng.toFixed(4)}`}
                          </p>
                        )}
                        {locationData && (
                          <p className="text-xs text-white/80">
                            Accuracy ±{Math.round(locationData.accuracy)} m
                            {gpsAccuracyLabel(locationData.accuracy)}
                          </p>
                        )}
                        {(geolocationError || gpsFailure?.message || policyError) && (
                          <p role="alert" className="mt-1 text-xs text-red-200">
                            {geolocationError || gpsFailure?.message || policyError}
                          </p>
                        )}
                      </div>
                      {!gpsIsUsable && !isLocating && gpsPolicy && (
                        <Button variant="ghost" size="sm" onClick={() => void getLocation(gpsPolicy)} className="text-white hover:bg-white/20">Retry</Button>
                      )}
                    </div>

                    <div className="flex gap-4">
                      <Button variant="outline" className="flex-1 bg-black/40 border-white/20 text-white hover:bg-white/20 h-12" onClick={retakePhoto} disabled={isSubmitting}>
                        Retake
                      </Button>
                      <Button
                        className="flex-1 bg-white text-black hover:bg-slate-200 h-12"
                        onClick={handleSubmit}
                        disabled={!photoData || !gpsIsUsable || isLocating || isSubmitting || isCapturingPhoto}
                      >
                        {isSubmitting ? "Submitting..." : "Submit"}
                      </Button>
                    </div>
                  </div>
                </>
              )}
              <canvas ref={canvasRef} className="hidden" />
            </div>
          </div>
        , document.body)}

      {/* Regularization Drawer */}
      <RegularizationDrawer 
        open={isRegularizationOpen} 
        onOpenChange={setIsRegularizationOpen} 
      />
    </>
  );
}
