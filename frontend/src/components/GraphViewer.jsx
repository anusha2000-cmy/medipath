import { useEffect, useMemo, useRef, useState } from 'react'
import ForceGraph2D from 'react-force-graph-2d'

const NODE_COLORS = {
  drug: '#0d9488',
  enzyme: '#7c3aed',
  effect: '#dc2626',
  protein: '#475569',
  other: '#64748b',
}

const NODE_LABELS = {
  drug: 'Drug',
  enzyme: 'Enzyme',
  effect: 'Effect',
  protein: 'Protein',
  other: 'Other',
}

function inferNodeType(name, drugNames = []) {
  const lower = name.toLowerCase()

  if (drugNames.some((drug) => drug.toLowerCase() === lower)) {
    return 'drug'
  }

  if (/^cyp[\d_a-z]+$/i.test(name.replace(/\s/g, '')) || /^CYP/.test(name)) {
    return 'enzyme'
  }

  if (
    lower.includes('risk') ||
    lower.includes('prolongation') ||
    lower.includes('myopathy') ||
    lower.includes('levels') ||
    lower.includes('effect') ||
    lower.includes('analges')
  ) {
    return 'effect'
  }

  if (lower.includes('cox') || lower.includes('reductase') || lower.includes('protein')) {
    return 'protein'
  }

  return drugNames.length ? 'other' : 'drug'
}

function buildGraphData(pathSteps, drugs) {
  const nodeMap = new Map()

  function addNode(name) {
    if (!nodeMap.has(name)) {
      nodeMap.set(name, {
        id: name,
        name,
        type: inferNodeType(name, drugs),
      })
    }
  }

  const links = pathSteps.map((step) => {
    addNode(step.source)
    addNode(step.target)

    return {
      source: step.source,
      target: step.target,
      label: step.edge_type.toLowerCase().replace(/_/g, ' '),
    }
  })

  return { nodes: [...nodeMap.values()], links }
}

function buildGraphDataFromPaths(paths, drugs) {
  const nodeMap = new Map()
  const linkMap = new Map()

  function addNode(name) {
    if (!nodeMap.has(name)) {
      nodeMap.set(name, {
        id: name,
        name,
        type: inferNodeType(name, drugs),
      })
    }
  }

  for (const path of paths) {
    for (const step of path) {
      addNode(step.source)
      addNode(step.target)

      const key = `${step.source}|${step.edge_type}|${step.target}`
      if (!linkMap.has(key)) {
        linkMap.set(key, {
          source: step.source,
          target: step.target,
          label: step.edge_type.toLowerCase().replace(/_/g, ' '),
        })
      }
    }
  }

  return { nodes: [...nodeMap.values()], links: [...linkMap.values()] }
}

function findHubNode(links) {
  const targetCounts = new Map()

  for (const link of links) {
    targetCounts.set(link.target, (targetCounts.get(link.target) || 0) + 1)
  }

  let hub = null
  let maxCount = 1

  for (const [nodeId, count] of targetCounts.entries()) {
    if (count > maxCount) {
      maxCount = count
      hub = nodeId
    }
  }

  return hub
}

function applyPathLayout(graphData) {
  const nodes = graphData.nodes.map((node) => ({ ...node }))
  const links = graphData.links.map((link) => ({ ...link }))

  const hub = findHubNode(links)
  const drugNodes = nodes.filter((node) => node.type === 'drug')
  const hubLinks = hub ? links.filter((link) => link.target === hub) : []

  if (hub && hubLinks.length >= 2) {
    nodes.forEach((node) => {
      if (node.id === hub) {
        node.fx = 0
        node.fy = 0
        return
      }

      const linkIndex = hubLinks.findIndex((link) => link.source === node.id)
      if (linkIndex >= 0) {
        const spread = Math.max(hubLinks.length - 1, 1)
        const x = -110 + (220 / spread) * linkIndex
        node.fx = x
        node.fy = -70
        return
      }

      const angle = (nodes.indexOf(node) / nodes.length) * Math.PI * 2
      node.fx = Math.cos(angle) * 90
      node.fy = Math.sin(angle) * 70
    })
  } else if (nodes.length === 3 && links.length === 2) {
    const sharedId = links[0].target === links[1].target ? links[0].target : null

    if (sharedId) {
      nodes.forEach((node) => {
        if (node.id === sharedId) {
          node.fx = 0
          node.fy = 0
        } else if (node.id === links[0].source) {
          node.fx = -110
          node.fy = 0
        } else if (node.id === links[1].source) {
          node.fx = 110
          node.fy = 0
        }
      })
    }
  } else if (nodes.length === 2 && links.length === 1) {
    nodes[0].fx = -80
    nodes[0].fy = 0
    nodes[1].fx = 80
    nodes[1].fy = 0
  } else if (drugNodes.length >= 2 && links.length >= drugNodes.length) {
    drugNodes.forEach((node, index) => {
      const spread = Math.max(drugNodes.length - 1, 1)
      node.fx = -110 + (220 / spread) * index
      node.fy = -60
    })

    const nonDrugNodes = nodes.filter((node) => node.type !== 'drug')
    nonDrugNodes.forEach((node, index) => {
      node.fx = (index - (nonDrugNodes.length - 1) / 2) * 80
      node.fy = 60
    })
  } else {
    nodes.forEach((node, index) => {
      const angle = (index / nodes.length) * Math.PI * 2
      node.fx = Math.cos(angle) * 90
      node.fy = Math.sin(angle) * 70
    })
  }

  return { nodes, links }
}

export default function GraphViewer({ path, paths, drugs = [] }) {
  const containerRef = useRef(null)
  const resolvedPaths = paths?.length ? paths : path?.length ? [path] : []
  const [dimensions, setDimensions] = useState({ width: 320, height: 280 })

  const graphData = useMemo(() => {
    const resolvedPaths = paths?.length ? paths : path?.length ? [path] : []

    if (!resolvedPaths.length) {
      return { nodes: [], links: [] }
    }

    const merged =
      resolvedPaths.length === 1
        ? buildGraphData(resolvedPaths[0], drugs)
        : buildGraphDataFromPaths(resolvedPaths, drugs)

    return applyPathLayout(merged)
  }, [path, paths, drugs])

  useEffect(() => {
    const element = containerRef.current
    if (!element) {
      return undefined
    }

    const observer = new ResizeObserver(([entry]) => {
      const { width } = entry.contentRect
      setDimensions({
        width: Math.max(width, 280),
        height: resolvedPaths.length > 1 ? 300 : 240,
      })
    })

    observer.observe(element)
    return () => observer.disconnect()
  }, [resolvedPaths.length])

  if (!resolvedPaths.length) {
    return null
  }

  const presentTypes = [...new Set(graphData.nodes.map((node) => node.type))]

  return (
    <div className="space-y-3">
      <div
        ref={containerRef}
        className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50"
      >
        <ForceGraph2D
          graphData={graphData}
          width={dimensions.width}
          height={dimensions.height}
          nodeLabel="name"
          linkLabel="label"
          nodeRelSize={7}
          nodeColor={(node) => NODE_COLORS[node.type] || NODE_COLORS.other}
          nodeCanvasObjectMode={() => 'replace'}
          nodeCanvasObject={(node, ctx, globalScale) => {
            const label = node.name
            const fontSize = Math.max(12 / globalScale, 4)
            const radius = 7

            ctx.beginPath()
            ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI, false)
            ctx.fillStyle = NODE_COLORS[node.type] || NODE_COLORS.other
            ctx.fill()

            ctx.font = `${fontSize}px Sans-Serif`
            ctx.textAlign = 'center'
            ctx.textBaseline = 'top'
            ctx.fillStyle = '#334155'
            ctx.fillText(label, node.x, node.y + radius + 2)
          }}
          nodePointerAreaPaint={(node, color, ctx) => {
            ctx.beginPath()
            ctx.arc(node.x, node.y, 10, 0, 2 * Math.PI, false)
            ctx.fillStyle = color
            ctx.fill()
          }}
          linkColor={() => '#94a3b8'}
          linkWidth={2}
          linkDirectionalArrowLength={4}
          linkDirectionalArrowRelPos={1}
          linkCurvature={0.15}
          cooldownTicks={80}
          enableNodeDrag
          backgroundColor="#f8fafc"
        />
      </div>

      <div className="flex flex-wrap gap-3 text-xs text-slate-600">
        {presentTypes.map((type) => (
          <span key={type} className="inline-flex items-center gap-1.5">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: NODE_COLORS[type] }}
            />
            {NODE_LABELS[type]}
          </span>
        ))}
      </div>
    </div>
  )
}
