import { useEffect, useRef, useState } from "react";
import { CircleMarker, Polygon, Polyline, useMap } from "react-leaflet";
import L from "leaflet";
import {
  LatLng,
  Player,
  useCreateExclusionZoneMutation,
} from "../../api/_liberationApi";

interface Props {
  drawing: boolean;
  setDrawing: (value: boolean) => void;
  side: Player;
}

export default function ExclusionZoneDrawer({ drawing, setDrawing, side }: Props) {
  const map = useMap();
  const [points, setPoints] = useState<LatLng[]>([]);
  const pointsRef = useRef<LatLng[]>([]);
  const [createZone] = useCreateExclusionZoneMutation();

  // Keep a ref in sync so the map event handlers always see the latest points
  // without needing `points` in the effect dependency array (which would
  // re-subscribe on every click and risk a stale closure).
  useEffect(() => {
    pointsRef.current = points;
  }, [points]);

  useEffect(() => {
    if (!map) return;
    if (!drawing) {
      pointsRef.current = [];
      setPoints([]);
      return;
    }

    const handleClick = (e: L.LeafletMouseEvent) => {
      const next = [
        ...pointsRef.current,
        { lat: e.latlng.lat, lng: e.latlng.lng },
      ];
      pointsRef.current = next;
      setPoints(next);
    };

    const finish = async (e: L.LeafletMouseEvent) => {
      L.DomEvent.preventDefault(e.originalEvent);
      if (pointsRef.current.length >= 3) {
        const name = window.prompt(
          "Name this exclusion zone:",
          `Zone ${new Date().toLocaleTimeString()}`,
        );
        if (name !== null) {
          try {
            await createZone({
              body: {
                name,
                side,
                coordinates: pointsRef.current,
              },
            }).unwrap();
          } catch (err: any) {
            // Surface server-side rejections (e.g. zone overlaps a front line)
            // as a notice to the user.
            const detail =
              err?.data?.detail ??
              "The exclusion zone could not be created.";
            window.alert(detail);
          }
        }
      }
      pointsRef.current = [];
      setPoints([]);
      setDrawing(false);
    };

    const blockBrowserMenu = (ev: Event) => ev.preventDefault();

    map.on("click", handleClick);
    map.on("contextmenu", finish);
    map.getContainer().addEventListener("contextmenu", blockBrowserMenu);

    return () => {
      map.off("click", handleClick);
      map.off("contextmenu", finish);
      map.getContainer().removeEventListener("contextmenu", blockBrowserMenu);
    };
  }, [map, drawing, createZone, setDrawing, side]);

  if (!drawing) {
    return null;
  }

  const previewPolygon = points.length >= 3 ? [...points, points[0]] : null;

  return (
    <>
      {points.length >= 2 && (
        <Polyline
          positions={points}
          color="#c85050"
          weight={2}
          dashArray="5,5"
          interactive={false}
        />
      )}
      {previewPolygon && (
        <Polygon
          positions={previewPolygon}
          color="#c85050"
          weight={1}
          fillColor="#c85050"
          fillOpacity={0.1}
          dashArray="5,5"
          interactive={false}
        />
      )}
      {points.map((point, index) => (
        <CircleMarker
          key={index}
          center={point}
          radius={4}
          color="#c85050"
          fillColor="#c85050"
          fillOpacity={1}
          interactive={false}
        />
      ))}
    </>
  );
}
