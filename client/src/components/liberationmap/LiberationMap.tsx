import { selectMapCenter } from "../../api/mapSlice";
import { useAppSelector } from "../../app/hooks";
import {
  Player,
  useDeleteExclusionZoneMutation,
  useListExclusionZonesQuery,
  useReplanExclusionZonesMutation,
} from "../../api/_liberationApi";
import AircraftLayer from "../aircraftlayer";
import AirDefenseRangeLayer from "../airdefenserangelayer";
import EmitterHighlightToggle from "../airdefenserangelayer/EmitterHighlightToggle";
import CombatLayer from "../combatlayer";
import ControlPointsLayer from "../controlpointslayer";
import CullingExclusionZones from "../cullingexclusionzones/CullingExclusionZones";
import ExclusionZoneDrawer from "../exclusionzones/ExclusionZoneDrawer";
import ExclusionZonesLayer from "../exclusionzones/ExclusionZonesLayer";
import FlightPlansLayer from "../flightplanslayer";
import FrontLinesLayer from "../frontlineslayer";
import Iadsnetworklayer from "../iadsnetworklayer";
import NavMeshLayer from "../navmesh/NavMeshLayer";
import LeafletRuler from "../ruler/Ruler";
import SupplyRoutesLayer from "../supplyrouteslayer";
import TerrainZonesLayers from "../terrainzones/TerrainZonesLayers";
import TgosLayer from "../tgoslayer/TgosLayer";
import { CoalitionThreatZones } from "../threatzones";
import { WaypointDebugZonesControls } from "../waypointdebugzones/WaypointDebugZonesControls";
import "./LiberationMap.css";
import { Map } from "leaflet";
import { useEffect, useRef, useState } from "react";
import { BasemapLayer } from "react-esri-leaflet";
import { LayersControl, MapContainer, ScaleControl } from "react-leaflet";

export default function LiberationMap() {
  const map = useRef<Map>(null);
  const [drawingZones, setDrawingZones] = useState(false);
  const [setupMode, setSetupMode] = useState(false);
  const [zoneSide, setZoneSide] = useState<Player>(Player.Blue);
  const { data: zones } = useListExclusionZonesQuery({ side: zoneSide });
  const [replan] = useReplanExclusionZonesMutation();
  const [deleteZone] = useDeleteExclusionZoneMutation();

  const handleDeleteZone = async (id: string) => {
    if (!window.confirm("Delete this exclusion zone?")) {
      return;
    }
    try {
      await deleteZone({ zoneId: id }).unwrap();
      // Re-plan so the map reflects the removed restriction.
      replan();
    } catch {
      // The cache invalidation will still refresh the list.
    }
  };
  const mapCenter = useAppSelector(selectMapCenter);

  // Recenter only when the campaign center changes (i.e. on game load), not on
  // every render. Running this on every render yanked the map back to center on
  // any interaction (entering setup mode, drawing a zone, etc.).
  useEffect(() => {
    map.current?.setView(mapCenter, map.current?.getZoom() ?? 8, {
      animate: true,
      duration: 1,
    });
  }, [mapCenter]);

  // Exclusion zone setup is manual-only via the "Set up exclusion zones"
  // button. There used to be an auto-prompt here when the Blue zone list was
  // empty, but that fired on every restart of a campaign that legitimately
  // has no Blue zones, and dismissing it via Finish wiped the loaded ATO
  // (see https://gitea.pitato.duckdns.org/pi/dcs-retribution/issues/10).

  const enterSetupMode = () => {
    if (zones && zones.length > 0) {
      const ok = window.confirm(
        "Changing exclusion zones will delete all currently planned missions. " +
          "Continue?",
      );
      if (!ok) {
        return;
      }
    }
    // Start the setup view centered on the campaign area so the player draws
    // zones in the right place, rather than the map's default location.
    map.current?.setView(mapCenter, map.current?.getZoom() ?? 8, {
      animate: true,
      duration: 1,
    });
    setSetupMode(true);
  };

  const finishSetup = () => {
    replan();
    setSetupMode(false);
    setDrawingZones(false);
  };

  const cancelSetup = () => {
    setSetupMode(false);
    setDrawingZones(false);
  };

  return (
    <div style={{ position: "relative", height: "100%", width: "100%" }}>
      <MapContainer
        zoom={map.current?.getZoom() ?? 8}
        zoomControl={false}
        ref={map}
      >
        <ScaleControl />
        <LeafletRuler />
        <LayersControl collapsed={false}>
          <LayersControl.BaseLayer name="Imagery Clarity" checked>
            <BasemapLayer name="ImageryClarity" />
          </LayersControl.BaseLayer>
          <LayersControl.BaseLayer name="Imagery Firefly">
            <BasemapLayer name="ImageryFirefly" />
          </LayersControl.BaseLayer>
          <LayersControl.BaseLayer name="Topographic">
            <BasemapLayer name="Topographic" />
          </LayersControl.BaseLayer>
          <LayersControl.Overlay name="Control points" checked>
            <ControlPointsLayer />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Aircraft" checked>
            <AircraftLayer />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Active combat" checked>
            <CombatLayer />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Air defenses" checked>
            <TgosLayer categories={["aa"]} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="LORAD">
            <TgosLayer categories={["aa"]} task={"LORAD"} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="MERAD">
            <TgosLayer categories={["aa"]} task={"MERAD"} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="SHORAD">
            <TgosLayer categories={["aa"]} task={"SHORAD"} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="AAA">
            <TgosLayer categories={["aa"]} task={"AAA"} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Factories" checked>
            <TgosLayer categories={["factory"]} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Ships" checked>
            <TgosLayer categories={["ship"]} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Other ground objects" checked>
            <TgosLayer
              categories={["aa", "factory", "ship"]}
              exclude
            />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Supply routes" checked>
            <SupplyRoutesLayer />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Front lines" checked>
            <FrontLinesLayer />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Enemy SAM threat range" checked>
            <AirDefenseRangeLayer blue={false} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Enemy SAM detection range">
            <AirDefenseRangeLayer blue={false} detection />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Enemy IADS Network">
            <Iadsnetworklayer blue={false} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Allied SAM threat range">
            <AirDefenseRangeLayer blue={true} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Allied SAM detection range">
            <AirDefenseRangeLayer blue={true} detection />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Highlight radar emitter on hover" checked>
            <EmitterHighlightToggle />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Allied IADS Network">
            <Iadsnetworklayer blue={true} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Selected flight plan">
            <FlightPlansLayer selectedOnly />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="All blue flight plans" checked>
            <FlightPlansLayer blue={true} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="All red flight plans">
            <FlightPlansLayer blue={false} />
          </LayersControl.Overlay>
        </LayersControl>
        <LayersControl position="topleft">
          <CoalitionThreatZones blue={true} />
          <CoalitionThreatZones blue={false} />
          <LayersControl.Overlay name="Blue navmesh">
            <NavMeshLayer blue={true} />
          </LayersControl.Overlay>
          <LayersControl.Overlay name="Red navmesh">
            <NavMeshLayer blue={false} />
          </LayersControl.Overlay>
          <TerrainZonesLayers />
          <CullingExclusionZones />
          <ExclusionZonesLayer />
          <WaypointDebugZonesControls />
        </LayersControl>
        <ExclusionZoneDrawer
          drawing={drawingZones}
          setDrawing={setDrawingZones}
          side={zoneSide}
        />
      </MapContainer>

      {/* Exclusion zone setup controls */}
      {setupMode && (
        <div
          style={{
            position: "absolute",
            top: "10px",
            left: "50px",
            zIndex: 1000,
            display: "flex",
            flexDirection: "column",
            gap: "6px",
            background: "#ffffff",
            border: "1px solid #999",
            borderRadius: "4px",
            padding: "8px",
            maxWidth: "320px",
          }}
        >
          <div style={{ fontSize: "13px", fontWeight: "bold" }}>
            Exclusion zone setup
          </div>
          <div style={{ fontSize: "12px" }}>
            Draw polygon(s) on the map by clicking vertices; right-click to
            close. Finishing will clear all planned missions and re-run the
            autoplanner.
          </div>
          <div style={{ fontSize: "12px" }}>
            <span style={{ fontWeight: "bold" }}>Apply to: </span>
            <label style={{ marginRight: "8px" }}>
              <input
                type="radio"
                name="zoneSide"
                checked={zoneSide === Player.Blue}
                onChange={() => setZoneSide(Player.Blue)}
              />{" "}
              Blue
            </label>
            <label>
              <input
                type="radio"
                name="zoneSide"
                checked={zoneSide === Player.Red}
                onChange={() => setZoneSide(Player.Red)}
              />{" "}
              Red
            </label>
          </div>
          <div style={{ fontSize: "11px", color: "#555" }}>
            {zoneSide === Player.Blue
              ? "These areas are excluded from your (Blue) autoplanner's attacks."
              : "These areas are excluded from the Red autoplanner's attacks."}
          </div>
          {zones && zones.length > 0 && (
            <div style={{ fontSize: "12px" }}>
              <div style={{ fontWeight: "bold" }}>
                Existing {zoneSide} zones:
              </div>
              {zones.map((z) => (
                <div
                  key={z.id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "6px",
                    marginTop: "2px",
                  }}
                >
                  <span
                    style={{
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {z.name}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleDeleteZone(z.id)}
                    style={{
                      padding: "2px 8px",
                      background: "#c85050",
                      color: "#fff",
                      border: "1px solid #999",
                      borderRadius: "4px",
                      cursor: "pointer",
                    }}
                  >
                    Delete
                  </button>
                </div>
              ))}
            </div>
          )}
          <div style={{ display: "flex", gap: "6px" }}>
            <button
              type="button"
              onClick={() => setDrawingZones(!drawingZones)}
              style={{
                padding: "6px 10px",
                background: drawingZones ? "#c85050" : "#ffffff",
                color: drawingZones ? "#ffffff" : "#000000",
                border: "1px solid #999",
                borderRadius: "4px",
                cursor: "pointer",
              }}
            >
              {drawingZones ? "Drawing… (right-click to close)" : "Draw zone"}
            </button>
            <button
              type="button"
              onClick={finishSetup}
              style={{
                padding: "6px 10px",
                background: "#4caf50",
                color: "#ffffff",
                border: "1px solid #999",
                borderRadius: "4px",
                cursor: "pointer",
              }}
            >
              Finish
            </button>
            <button
              type="button"
              onClick={cancelSetup}
              style={{
                padding: "6px 10px",
                background: "#ffffff",
                color: "#000000",
                border: "1px solid #999",
                borderRadius: "4px",
                cursor: "pointer",
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Entry button when not in setup mode */}
      {!setupMode && (
        <button
          type="button"
          onClick={enterSetupMode}
          style={{
            position: "absolute",
            top: "10px",
            left: "50px",
            zIndex: 1000,
            padding: "6px 10px",
            background: "#ffffff",
            color: "#000000",
            border: "1px solid #999",
            borderRadius: "4px",
            cursor: "pointer",
          }}
        >
          Set up exclusion zones
        </button>
      )}
    </div>
  );
}
