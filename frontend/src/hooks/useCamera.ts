import { useState, useRef, useEffect, useCallback } from "react";

export type CameraFacingMode = "user" | "environment";

export interface VideoElementLike {
  videoWidth: number;
  videoHeight: number;
  readyState: number;
  paused: boolean;
  ended: boolean;
}

/**
 * Determines whether the camera preview and captured canvas should be horizontally mirrored.
 * Only front-facing ("user") cameras are mirrored so selfies feel natural without reversing rear-camera text/scenes.
 */
export function shouldMirrorCamera(facingMode: CameraFacingMode): boolean {
  return facingMode === "user";
}

/**
 * Checks whether the HTMLVideoElement has valid dimensions, decoded frame state, and active playback.
 * Note: This is a necessary readiness check, though it cannot guarantee image brightness in dark environments.
 */
export function isVideoElementReadyForCapture(video: VideoElementLike | null | undefined): boolean {
  if (!video) return false;
  return (
    video.videoWidth > 0 &&
    video.videoHeight > 0 &&
    video.readyState >= 2 &&
    !video.paused &&
    !video.ended
  );
}

/**
 * Checks whether a MediaStream still has at least one live video track.
 */
export function hasLiveVideoTrack(stream: MediaStream | null | undefined): boolean {
  if (!stream) return false;
  return stream.getVideoTracks().some((track) => track.readyState === "live");
}

/**
 * Resolves the actual facing mode reported by the active video track when available,
 * falling back to the requested mode if the browser does not expose getSettings().facingMode.
 */
export function resolveActualFacingMode(
  stream: MediaStream | null | undefined,
  requestedMode: CameraFacingMode
): CameraFacingMode {
  const track = stream?.getVideoTracks?.()[0];
  const reported = track?.getSettings?.().facingMode;
  if (reported === "user" || reported === "environment") {
    return reported;
  }
  return requestedMode;
}

/**
 * Maps browser MediaDevices errors to user-friendly messages.
 */
export function mapCameraError(err: unknown): string {
  const name = (err as { name?: string })?.name || "";
  const message = (err as { message?: string })?.message || "";

  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Camera permission was denied. Please allow camera access in your browser settings.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No camera device was found on this device.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Camera is currently in use by another application.";
  }
  if (name === "OverconstrainedError" || name === "ConstraintNotSatisfiedError") {
    return "Requested camera mode is not supported on this device.";
  }
  return message || "Could not access camera. Please check permissions.";
}

interface UseCameraOptions {
  defaultFacingMode?: CameraFacingMode;
  onError?: (message: string) => void;
}

export function useCamera(options: UseCameraOptions = {}) {
  const { defaultFacingMode = "user", onError } = options;

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const requestIdRef = useRef(0);
  const frameWaitCleanupRef = useRef<(() => void) | null>(null);
  const isMountedRef = useRef(true);
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  const [stream, setStream] = useState<MediaStream | null>(null);
  const [facingMode, setFacingMode] = useState<CameraFacingMode>(defaultFacingMode);
  const [isInitializing, setIsInitializing] = useState(false);
  const [isReady, setIsReady] = useState(false);
  const [canSwitchCamera, setCanSwitchCamera] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const clearPendingFrameWait = useCallback(() => {
    if (frameWaitCleanupRef.current) {
      frameWaitCleanupRef.current();
      frameWaitCleanupRef.current = null;
    }
  }, []);

  const stopTracks = useCallback((targetStream: MediaStream | null) => {
    if (!targetStream) return;
    targetStream.getTracks().forEach((track) => {
      try {
        track.stop();
      } catch {
        // Ignore already-stopped track errors
      }
    });
  }, []);

  const stopCamera = useCallback(() => {
    requestIdRef.current += 1;
    clearPendingFrameWait();

    if (streamRef.current) {
      stopTracks(streamRef.current);
      streamRef.current = null;
    }
    if (videoRef.current && videoRef.current.srcObject) {
      videoRef.current.srcObject = null;
    }
    if (isMountedRef.current) {
      setStream(null);
      setIsInitializing(false);
      setIsReady(false);
    }
  }, [clearPendingFrameWait, stopTracks]);

  const refreshCameraCapabilities = useCallback(async () => {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) return;
      const devices = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = devices.filter((d) => d.kind === "videoinput");
      if (isMountedRef.current && videoInputs.length > 0) {
        setCanSwitchCamera(videoInputs.length > 1);
      }
    } catch {
      // Keep default true if device enumeration is restricted
    }
  }, []);

  const waitForDecodedFrame = useCallback(
    (video: HTMLVideoElement, requestId: number) => {
      clearPendingFrameWait();

      let cancelled = false;
      let rafId: number | null = null;
      let rvfcId: number | null = null;
      let fallbackTimer: ReturnType<typeof setTimeout> | null = null;

      const videoWithRvfc = video as HTMLVideoElement & {
        requestVideoFrameCallback?: (cb: () => void) => number;
        cancelVideoFrameCallback?: (id: number) => void;
      };

      const cleanup = () => {
        cancelled = true;
        video.removeEventListener("loadeddata", scheduleFrameCheck);
        video.removeEventListener("playing", scheduleFrameCheck);
        if (rafId !== null) cancelAnimationFrame(rafId);
        if (rvfcId !== null && videoWithRvfc.cancelVideoFrameCallback) {
          videoWithRvfc.cancelVideoFrameCallback(rvfcId);
        }
        if (fallbackTimer !== null) clearTimeout(fallbackTimer);
      };

      const markReadyIfValid = () => {
        if (cancelled || !isMountedRef.current || requestId !== requestIdRef.current) return;
        if (isVideoElementReadyForCapture(video) && hasLiveVideoTrack(streamRef.current)) {
          setIsReady(true);
          setIsInitializing(false);
          cleanup();
          frameWaitCleanupRef.current = null;
        }
      };

      function scheduleFrameCheck() {
        if (cancelled || requestId !== requestIdRef.current) return;

        if (typeof videoWithRvfc.requestVideoFrameCallback === "function") {
          rvfcId = videoWithRvfc.requestVideoFrameCallback(() => {
            markReadyIfValid();
          });
        } else {
          rafId = requestAnimationFrame(() => {
            rafId = requestAnimationFrame(() => {
              markReadyIfValid();
            });
          });
        }
      }

      frameWaitCleanupRef.current = cleanup;
      video.addEventListener("loadeddata", scheduleFrameCheck);
      video.addEventListener("playing", scheduleFrameCheck);

      if (video.readyState >= 2 && !video.paused) {
        scheduleFrameCheck();
      }

      // Safety fallback in case playing/loadeddata fired before listener attachment
      fallbackTimer = setTimeout(() => {
        markReadyIfValid();
      }, 300);
    },
    [clearPendingFrameWait]
  );

  const attachStreamToVideo = useCallback(
    async (targetStream: MediaStream, requestId: number) => {
      const video = videoRef.current;
      if (!video) return;

      if (video.srcObject !== targetStream) {
        video.srcObject = targetStream;
      }

      try {
        await video.play();
      } catch {
        // Autoplay with muted+playsInline generally succeeds; ignore transient AbortError on rapid switch
      }

      if (!isMountedRef.current || requestId !== requestIdRef.current) return;
      waitForDecodedFrame(video, requestId);
    },
    [waitForDecodedFrame]
  );

  const startCamera = useCallback(
    async (requestedMode?: CameraFacingMode) => {
      const targetMode = requestedMode || facingMode;
      const requestId = ++requestIdRef.current;

      clearPendingFrameWait();
      if (streamRef.current) {
        stopTracks(streamRef.current);
        streamRef.current = null;
      }
      if (videoRef.current) {
        videoRef.current.srcObject = null;
      }

      if (isMountedRef.current) {
        setError(null);
        setStream(null);
        setIsReady(false);
        setIsInitializing(true);
      }

      if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
        const msg = "Camera is not supported in this browser.";
        if (isMountedRef.current && requestId === requestIdRef.current) {
          setError(msg);
          setIsInitializing(false);
          onErrorRef.current?.(msg);
        }
        return;
      }

      try {
        let mediaStream: MediaStream;
        try {
          mediaStream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: { ideal: targetMode } },
            audio: false,
          });
        } catch (constraintErr) {
          const errName = (constraintErr as { name?: string })?.name;
          if (errName === "OverconstrainedError" || errName === "NotFoundError") {
            mediaStream = await navigator.mediaDevices.getUserMedia({
              video: true,
              audio: false,
            });
          } else {
            throw constraintErr;
          }
        }

        // Discard stream if modal closed, unmounted, or superseded by a newer request
        if (!isMountedRef.current || requestId !== requestIdRef.current) {
          stopTracks(mediaStream);
          return;
        }

        const actualMode = resolveActualFacingMode(mediaStream, targetMode);
        streamRef.current = mediaStream;
        setStream(mediaStream);
        setFacingMode(actualMode);

        await refreshCameraCapabilities();
        if (!isMountedRef.current || requestId !== requestIdRef.current) {
          return;
        }

        if (videoRef.current) {
          await attachStreamToVideo(mediaStream, requestId);
        }
      } catch (err) {
        if (!isMountedRef.current || requestId !== requestIdRef.current) return;
        const msg = mapCameraError(err);
        setError(msg);
        setIsInitializing(false);
        setIsReady(false);
        onErrorRef.current?.(msg);
      }
    },
    [attachStreamToVideo, clearPendingFrameWait, facingMode, refreshCameraCapabilities, stopTracks]
  );

  const switchCamera = useCallback(async () => {
    const nextMode: CameraFacingMode = facingMode === "user" ? "environment" : "user";
    await startCamera(nextMode);
  }, [facingMode, startCamera]);

  // Attach stream if the video element mounts after getUserMedia resolved
  useEffect(() => {
    if (stream && videoRef.current && videoRef.current.srcObject !== stream) {
      attachStreamToVideo(stream, requestIdRef.current);
    }
  }, [stream, attachStreamToVideo]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      requestIdRef.current += 1;
      clearPendingFrameWait();
      if (streamRef.current) {
        stopTracks(streamRef.current);
        streamRef.current = null;
      }
    };
  }, [clearPendingFrameWait, stopTracks]);

  return {
    videoRef,
    stream,
    facingMode,
    isInitializing,
    isReady,
    canSwitchCamera,
    error,
    startCamera,
    stopCamera,
    switchCamera,
  };
}
