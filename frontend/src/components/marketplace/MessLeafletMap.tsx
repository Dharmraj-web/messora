import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { MarketplaceMessCard } from '../../types';

const SHIRPUR_CENTER: [number, number] = [21.3512, 74.8805];

export function MessLeafletMap({
  messes,
  selectedId,
  userCoords,
  onSelectMess,
}: {
  messes: MarketplaceMessCard[];
  selectedId: string | null;
  userCoords: { lat: number; lng: number } | null;
  onSelectMess: (messId: string) => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: SHIRPUR_CENTER,
      zoom: 14,
      zoomControl: true,
      scrollWheelZoom: true,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const boundsPoints: Array<[number, number]> = [];

    if (userCoords) {
      boundsPoints.push([userCoords.lat, userCoords.lng]);
      const userIcon = L.divIcon({
        className: 'messora-user-pin',
        html: `<div style="background:#2563EB;color:#fff;border:2px solid #fff;border-radius:999px;padding:3px 9px;font-size:11px;font-weight:800;box-shadow:0 4px 12px rgba(0,0,0,.22);white-space:nowrap;">You</div>`,
        iconSize: [44, 24],
        iconAnchor: [22, 12],
      });
      L.marker([userCoords.lat, userCoords.lng], { icon: userIcon }).addTo(group);
    }

    messes.forEach((mess) => {
      if (mess.latitude == null || mess.longitude == null) return;
      const lat = Number(mess.latitude);
      const lng = Number(mess.longitude);
      boundsPoints.push([lat, lng]);

      const active = selectedId === mess.id;
      const priceLabel =
        mess.min_individual_price != null
          ? `₹${Math.round(Number(mess.min_individual_price))}`
          : mess.min_subscription_price != null
            ? `₹${Math.round(Number(mess.min_subscription_price))}/mo`
            : 'Mess';
      const shortName = mess.name.split(' ').slice(0, 2).join(' ');

      const icon = L.divIcon({
        className: 'messora-map-pin',
        html: `<div style="background:${active ? '#0F3D2E' : '#FFFFFF'};color:${active ? '#FFFFFF' : '#0F3D2E'};border:2px solid ${
          active ? '#F59E0B' : '#15803D'
        };border-radius:999px;padding:4px 10px;font-size:11px;font-weight:800;box-shadow:0 4px 14px rgba(15,61,46,.22);white-space:nowrap;display:inline-flex;align-items:center;gap:4px;"><span>${shortName}</span><span style="opacity:.85;">• ${priceLabel}</span></div>`,
        iconSize: [140, 28],
        iconAnchor: [70, 14],
      });

      const marker = L.marker([lat, lng], { icon, zIndexOffset: active ? 500 : 100 });
      marker.on('click', () => onSelectMess(mess.id));
      marker.addTo(group);
    });

    if (boundsPoints.length > 1) {
      map.fitBounds(boundsPoints, { padding: [36, 36], maxZoom: 15 });
    } else if (boundsPoints.length === 1) {
      map.setView(boundsPoints[0], 15);
    } else {
      map.setView(SHIRPUR_CENTER, 14);
    }
  }, [messes, selectedId, userCoords, onSelectMess]);

  return (
    <div
      ref={containerRef}
      aria-label="Interactive OpenStreetMap mess locations"
      className="h-[340px] w-full overflow-hidden rounded-2xl border border-emerald-200 bg-emerald-50/40 sm:h-[400px]"
    />
  );
}
