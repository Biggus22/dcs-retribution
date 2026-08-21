import { LayerGroup, Polygon } from "react-leaflet";
import { LayersControl } from "react-leaflet";
import { Player, useListExclusionZonesQuery } from "../../api/_liberationApi";

const ZONE_COLORS: Record<Player, string> = {
  [Player.Blue]: "#3a6ea5",
  [Player.Red]: "#c85050",
  [Player.Neutral]: "#888888",
};

export default function ExclusionZonesLayer() {
  // Render every side's zones so the player can see both Blue and Red
  // exclusions during planning (Red zones only constrain the Red planner,
  // but they should still be visible on the map).
  const { data: blueZones } = useListExclusionZonesQuery({ side: Player.Blue });
  const { data: redZones } = useListExclusionZonesQuery({ side: Player.Red });
  const zones = [...(blueZones ?? []), ...(redZones ?? [])];

  if (!zones || zones.length === 0) {
    return null;
  }

  return (
    <LayersControl.Overlay name="Exclusion zones" checked>
      <LayerGroup>
        {zones.map((zone) => {
          const color = ZONE_COLORS[zone.side] ?? "#c85050";
          return (
            <Polygon
              key={zone.id}
              positions={zone.polygon}
              color={color}
              weight={2}
              fillColor={color}
              fillOpacity={0.15}
              dashArray="5,5"
              interactive={false}
            />
          );
        })}
      </LayerGroup>
    </LayersControl.Overlay>
  );
}
