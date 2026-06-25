const API_BASE = 'http://localhost:8000'

export async function checkInteractions(userText) {
  const response = await fetch(`${API_BASE}/check-interactions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_text: userText }),
  })

  const data = await response.json()

  if (!response.ok) {
    throw new Error(data.detail || 'Something went wrong checking interactions.')
  }

  return data
}
