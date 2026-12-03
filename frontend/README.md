# Amy — Web Frontend

The chat UI for Amy, built with React 19, Vite, TypeScript, Tailwind CSS 4 and shadcn/ui (Base UI primitives).

For the project overview, backend setup and deployment, see the [main README](../README.md).

## Requirements

- Node.js 22 (the same version the Docker build uses)
- The FastAPI backend running locally on port 8080 (see the main README)

## Local development

```bash
cp .env.example .env   # sets VITE_API_URL=http://localhost:8080
npm ci
npm run dev            # http://localhost:5173
```

`VITE_API_URL` is the backend base URL. When it is empty, the app calls the API on the same origin it was served from. This is how it runs in production, where FastAPI serves the built files.

## Scripts

| Command             | What it does                                    |
|---------------------|-------------------------------------------------|
| `npm run dev`       | Start the Vite dev server with hot reload       |
| `npm run build`     | Type-check and build into `dist/`               |
| `npm run preview`   | Serve the `dist/` build locally                 |
| `npm run lint`      | Run ESLint                                      |
| `npm run typecheck` | Run the TypeScript compiler without emitting    |
| `npm run format`    | Format the code with Prettier                   |
| `npm run format:check` | Check formatting without writing (used in CI) |

## Structure

```text
src/
├── App.tsx              Chat screen: messages, input, Web/Deep Search toggles
├── lib/api.ts           API client and request/response types
├── components/
│   ├── AmyLogo.tsx
│   ├── theme-provider.tsx
│   └── ui/              shadcn/ui components
└── index.css            Tailwind setup and theme tokens (light/dark)
```

The types in `src/lib/api.ts` mirror the backend Pydantic models in `backend/app/models.py`. When you change one, update the other.

## Adding shadcn/ui components

```bash
npx shadcn@latest add <component>
```

Components are added to `src/components/ui/` using the settings in `components.json`.
