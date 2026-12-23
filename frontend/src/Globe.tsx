import { useEffect, useState } from "react"
import { useMotionPreference } from "./common"

// Coarse coastlines in longitude/latitude. Rasterize once into a one-degree lookup.
const coastlines = [
  // Africa
  "-17,15 -17,21 -10,29 -6,36 10,37 12,33 20,30 22,33 33,31 36,23 43,12 51,12 48,4 42,-1 39,-6 41,-14 35,-20 33,-27 28,-33 18,-35 12,-20 13,-10 8,4 0,5 -8,4 -14,9",
  // Europe and Asia
  "-10,36 -10,44 -2,44 -5,48 2,51 9,54 14,54 22,59 26,65 18,68 14,63 18,56 8,58 5,62 16,69 28,71 40,67 42,63 55,69 68,68 70,73 77,72 94,78 105,76 112,73 126,72 142,73 151,70 180,69 180,61 165,58 158,50 156,57 140,59 141,48 131,42 128,34 122,40 119,36 123,31 118,24 108,20 106,10 100,14 104,2 99,8 95,17 89,22 82,16 77,7 70,20 66,25 58,25 56,27 49,30 55,25 60,22 54,16 44,12 35,28 36,36 27,36 26,41 23,40 24,35 19,40 14,45 18,40 15,38 10,44 4,43 0,38",
  // North America, Central America, Canadian Arctic
  "-168,66 -155,72 -142,70 -133,69 -123,70 -113,68 -101,72 -83,69 -96,61 -92,55 -83,51 -78,59 -77,64 -68,60 -60,54 -55,51 -67,48 -59,45 -71,42 -76,36 -81,31 -81,25 -85,30 -94,30 -97,23 -94,18 -86,22 -88,16 -83,15 -82,10 -77,8 -82,8 -91,14 -100,17 -106,22 -111,30 -116,29 -125,42 -123,49 -132,55 -141,60 -151,59 -161,55 -157,61 -166,62",
  "-118,73 -108,77 -93,76 -88,81 -65,83 -62,77 -80,72 -62,65 -77,63 -87,70",
  // South America and Greenland
  "-81,7 -75,11 -69,12 -61,10 -50,3 -49,0 -36,-5 -35,-9 -39,-17 -42,-23 -49,-27 -54,-34 -58,-38 -64,-44 -66,-54 -73,-55 -76,-47 -72,-32 -70,-20 -78,-10 -81,-4",
  "-73,78 -62,82 -37,84 -15,81 -21,73 -22,68 -42,59 -52,62 -54,71",
  // Australia and islands
  "113,-22 120,-18 129,-14 135,-12 139,-18 143,-10 149,-19 154,-27 149,-36 141,-39 131,-32 115,-35",
  "166,-46 172,-41 178,-36 177,-41 168,-47",
  "44,-25 44,-17 50,-12 49,-20 47,-25",
  "-8,50 -4,54 -6,58 -2,59 2,52",
  "-11,51 -10,55 -6,56 -6,52",
  "-24,64 -20,67 -13,66 -15,63",
  "130,31 139,37 141,44 145,44 142,36 134,33",
  "95,6 106,-6 114,-8 107,-8 99,0",
  "108,2 118,7 119,1 116,-5 110,-3",
  "130,-2 142,-3 151,-9 145,-10 136,-5",
  "119,18 123,17 126,7 122,8",
  "-85,22 -78,22 -74,20 -81,20",
]
function makeMap() {
  const land = new Set<number>()
  for (const path of coastlines) {
    const points = path.split(" ").map((pair) => pair.split(",").map(Number))
    for (let lat = -60; lat <= 83; lat++) {
      const edges: number[] = []
      points.forEach(([x, y], i) => {
        const [x2, y2] = points[(i + 1) % points.length]
        if (y > lat !== y2 > lat) edges.push(x + ((lat - y) * (x2 - x)) / (y2 - y))
      })
      edges.sort((a, b) => a - b)
      for (let i = 0; i < edges.length; i += 2) {
        for (let lon = Math.ceil(edges[i]); lon < edges[i + 1]; lon++) land.add(lat * 360 + lon)
      }
    }
  }
  return land
}

const land = makeMap()
const cols = 104,
  rows = 54
const tilt = 0.32,
  deg = 180 / Math.PI
// Inverse orthographic projection. Only the visible hemisphere contributes glyphs.
const samples = Array.from({ length: rows * cols }, (_, n) => {
  const x = (((n % cols) + 0.5) * 2) / cols - 1,
    y = 1 - ((Math.floor(n / cols) + 0.5) * 2) / rows
  if (x * x + y * y > 1) return null
  const z = Math.sqrt(1 - x * x - y * y)
  const lat = Math.round(Math.asin(y * Math.cos(tilt) + z * Math.sin(tilt)) * deg)
  const lon = Math.atan2(x, z * Math.cos(tilt) - y * Math.sin(tilt)) * deg
  const light = 0.5 * z + 0.32 * y - 0.26 * x + 0.28
  return { lat, lon, light }
})

function renderGlobe(angle: number) {
  const layers = ["", "", ""]
  samples.forEach((s, n) => {
    if (n > 0 && n % cols === 0) layers.forEach((_, i) => (layers[i] += "\n"))
    let shade = -1,
      char = " "
    if (s) {
      const lon = ((Math.round(s.lon + angle) + 540) % 360) - 180
      const key = s.lat * 360 + lon
      const noise = ((((key * 16807) % 101) + 101) % 101) / 101
      const brightness = s.light + noise * 0.48
      const continent = land.has(key) || s.lat < -71 + noise * 4
      if (continent) {
        shade = brightness > 0.8 ? 2 : 1
        char = brightness > 1.17 ? "@" : brightness > 0.91 ? "$" : brightness > 0.6 ? "x" : "+"
      } else {
        shade = brightness > 1.26 ? 1 : 0
        char = brightness > 1.28 ? "+" : brightness > 0.99 ? ";" : brightness > 0.36 ? "." : " "
      }
    }
    for (let i = 0; i < 3; i++) layers[i] += i === shade ? char : " "
  })
  return layers
}

export default function Globe() {
  const reduced = useMotionPreference()
  const [paused, setPaused] = useState(false)
  const [angle, setAngle] = useState(18)
  useEffect(() => {
    if (paused || reduced) return
    const timer = setInterval(() => {
      if (!document.hidden) setAngle((a) => (a + 0.42) % 360)
    }, 120)
    return () => clearInterval(timer)
  }, [paused, reduced])
  return (
    <figure className="globe">
      <div className="sphere" aria-hidden="true">
        {renderGlobe(angle).map((s, i) => (
          <pre key={i}>{s}</pre>
        ))}
      </div>
      <figcaption>
        ascii globe{" "}
        {!reduced && (
          <button
            onClick={() => setPaused((v) => !v)}
            aria-label={paused ? "resume globe rotation" : "pause globe rotation"}
          >
            [ {paused ? "resume" : "pause"} ]
          </button>
        )}
      </figcaption>
    </figure>
  )
}
