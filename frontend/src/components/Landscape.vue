<script setup lang="ts">
// Draw ridgelines once, using a fixed seed so the landscape stays still on refresh.
type Point = [number, number]
let seed = 2026
function random() {
  seed = (seed * 16807) % 2147483647
  return seed / 2147483647
}
function ridge(knots: Point[], roughness: number, trees = 0) {
  let path = ''
  let forest = ''
  function segment(a: Point, b: Point, amplitude: number) {
    const [x, y] = a
    if (b[0] - x > 2) {
      const mid: Point = [(x + b[0]) / 2, (y + b[1]) / 2 + (random() - .5) * amplitude]
      segment(a, mid, amplitude * .62)
      segment(mid, b, amplitude * .62)
    } else {
      path += (path ? 'L' : 'M') + Math.round(x) + ' ' + y.toFixed(1)
      if (trees && random() > .42) {
        const h = trees * (.12 + random() ** 3) * (.2 + (x / 1000) ** 4)
        const w = h * .19
        forest += 'M' + Math.round(x) + ' ' + (y - h).toFixed(1)
        for (const [dx, dy] of [[.58,.54],[.32,.48],[1,.86],[.59,.78],[1.12,1.1],[-1.12,1.1],[-.59,.78],[-1,.86],[-.32,.48],[-.58,.54]]) {
          forest += 'L' + (x + w * dx).toFixed(1) + ' ' + (y + h * (dy - 1)).toFixed(1)
        }
        forest += 'Z'
      }
    }
  }
  for (let i = 1; i < knots.length; i++) segment(knots[i - 1], knots[i], roughness)
  return path + 'L1000 230H0Z' + forest
}
const far = ridge([[0,150],[310,97],[385,112],[465,72],[490,80],[565,46],[636,89],[667,80],[708,106],[785,68],[827,81],[926,32],[1000,60]],14)
const mid = ridge([[0,154],[220,126],[308,96],[352,103],[437,124],[510,96],[546,89],[584,104],[623,99],[688,125],[751,96],[776,101],[840,73],[900,91],[1000,40]],13)
const east = ridge([[0,190],[439,182],[693,142],[773,119],[798,122],[862,100],[907,77],[933,75],[1000,40]],9,6)
const west = ridge([[0,199],[232,140],[324,147],[397,126],[425,128],[457,136],[490,130],[531,145],[575,148],[640,165],[705,169],[815,194],[1000,180]],8,6)
const near = ridge([[0,234],[516,222],[659,192],[749,172],[843,138],[912,129],[941,109],[1000,86]],7,15)
const front = ridge([[0,239],[580,234],[724,216],[836,194],[880,175],[917,172],[953,151],[1000,150]],6,37)
const mist = Array.from({length: 30}, () => ({
  x: 350 + random() * 650, y: 105 + random() * 92, width: 45 + random() * 160,
}))
</script>

<template>
  <svg class="landscape" viewBox="0 0 1000 220" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id="sky" x2="0" y2="1">
        <stop stop-color="#ffd4a1"/><stop offset=".53" stop-color="#ffe8bf"/><stop offset="1" stop-color="#fdb992"/>
      </linearGradient>
      <radialGradient id="sunlight">
        <stop stop-color="#fffced"/><stop offset=".35" stop-color="#fff2be" stop-opacity=".9"/><stop offset="1" stop-color="#fff2cd" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="haze" x2="0" y2="1">
        <stop stop-color="#ef8d52"/><stop offset="1" stop-color="#ffcc98"/>
      </linearGradient>
      <linearGradient id="range" x2=".25" y2="1">
        <stop stop-color="#d57647"/><stop offset=".8" stop-color="#ffa365"/>
      </linearGradient>
      <linearGradient id="near" x2=".85" y2=".5">
        <stop stop-color="#f7a451"/><stop offset="1" stop-color="#bb542e"/>
      </linearGradient>
      <linearGradient id="foreground" x2="1" y2="0">
        <stop offset=".45" stop-color="#ffb16b"/><stop offset="1" stop-color="#883923"/>
      </linearGradient>
      <radialGradient id="mist"><stop stop-color="#fff4df" stop-opacity=".55"/><stop offset="1" stop-color="#fff0df" stop-opacity="0"/></radialGradient>
    </defs>
    <path fill="url(#sky)" d="M0 0H1000V220H0Z"/>
    <ellipse cx="702" cy="82" rx="221" ry="180" fill="url(#sunlight)"/>
    <circle cx="702" cy="80" r="42" fill="#fffdef"/>
    <path :d="far" fill="#f9b476" opacity=".6"/>
    <path :d="mid" fill="url(#haze)"/>
    <path :d="east" fill="url(#range)"/>
    <path :d="west" fill="#e78a50"/>
    <ellipse v-for="(cloud,i) in mist" :key="i" :cx="cloud.x" :cy="cloud.y" :rx="cloud.width" ry="8" fill="url(#mist)"/>
    <path :d="near" fill="url(#near)"/>
    <path :d="front" fill="url(#foreground)"/>
    <g fill="none" stroke="#874121" stroke-width="1.6" stroke-linecap="round">
      <path d="M549 56q6 -2 10 3 2-7 10-8m22-12q5 0 7 4 2-5 7-6m-19 32q3-1 6 2 1-4 5-5m29-12q3-1 5 2 1-3 4-4"/>
    </g>
  </svg>
</template>
