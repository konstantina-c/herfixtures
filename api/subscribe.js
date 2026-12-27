// Email signup: checks the request, then adds the address to the HerFixtures
// list in Beehiiv. Rate limiting is not done here: a function keeps no memory
// between calls, so it lives in a Vercel Firewall rule on this path.

const BEEHIIV_URL =
  'https://api.beehiiv.com/v2/publications/pub_f9b23a38-5505-4cd0-a8d8-3458ced05820/subscriptions';
const EMAIL_MAX = 254; // the longest address email can deliver to
const EMAIL_RE = /^[^\s@<>()[\]\\,;:"]+@[^\s@.<>()[\]\\,;:"]+(\.[^\s@.<>()[\]\\,;:"]+)+$/;
const LEAGUE_MAX = 200;

// Browsers always send Origin on a POST. It must be the site that served the
// page, so this works on production and on Previews, and nowhere else.
function isSameOrigin(req) {
  try {
    return new URL(req.headers.origin).host === req.headers.host;
  } catch {
    return false;
  }
}

// req.body throws when the JSON is malformed.
function readBody(req) {
  try {
    const body = req.body;
    return body && typeof body === 'object' ? body : null;
  } catch {
    return null;
  }
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return res.status(405).json({ error: 'Method not allowed' });
  }
  if (!isSameOrigin(req)) {
    return res.status(403).json({ error: 'Forbidden' });
  }

  const body = readBody(req);
  const email = typeof body?.email === 'string' ? body.email.trim() : '';
  if (!email || email.length > EMAIL_MAX || !EMAIL_RE.test(email)) {
    return res.status(400).json({ error: 'Valid email required' });
  }

  const league = body.league ?? '';
  if (typeof league !== 'string') {
    return res.status(400).json({ error: 'Invalid league' });
  }
  const suggestion = league.replace(/[\u0000-\u001f\u007f]+/g, ' ').trim().slice(0, LEAGUE_MAX);

  const payload = {
    email,
    // Someone who unsubscribed stays unsubscribed: anyone can type their address here.
    reactivate_existing: false,
    send_welcome_email: true,
  };
  if (suggestion) {
    payload.custom_fields = [{ name: 'Favourite League or Team', value: suggestion }];
  }

  try {
    const response = await fetch(BEEHIIV_URL, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${process.env.BEEHIIV_API_KEY}`,
      },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(8000),
    });
    if (response.ok) {
      return res.status(200).json({ success: true });
    }
    // Status only: Beehiiv's reply can repeat the address, and logs should not hold it.
    console.error('Beehiiv error: HTTP', response.status);
  } catch (err) {
    console.error('Beehiiv request failed:', err.name);
  }
  return res.status(502).json({ error: 'Subscription failed' });
}
