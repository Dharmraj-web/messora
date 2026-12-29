import { Link } from 'react-router-dom';
import { RefreshCw, WifiOff } from 'lucide-react';
import { PublicLayout } from '../../components/layout/Layouts';
import { Button, Card, MessoraLogo } from '../../components/ui/Primitives';
import { probeBackendHealth } from '../../hooks/useNetworkStatus';

export function OfflinePage() {
  return (
    <PublicLayout>
      <div className="mx-auto max-w-lg px-4 py-16">
        <Card className="space-y-4 p-8 text-center">
          <div className="flex justify-center">
            <MessoraLogo variant="full" surface="light" size="sm" className="items-center" />
          </div>
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-amber-100 text-amber-700">
            <WifiOff className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-extrabold text-[#0F3D2E]">You&apos;re Offline</h1>
          <p className="text-sm text-gray-600">
            Live payments, meal pass QR tokens, and pass verification require an active internet connection.
          </p>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <Button onClick={() => void probeBackendHealth().then((ok) => ok && window.location.reload())}>
              <RefreshCw className="h-4 w-4" />
              <span>Try Again</span>
            </Button>
            <Link to="/explore">
              <Button variant="outline">Browse Cached Messes</Button>
            </Link>
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}
