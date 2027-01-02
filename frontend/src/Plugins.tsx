import { apiRoot, useApi } from "./api"
import { ErrorLine, Loading } from "./common"

export function Plugins({ run, select }: { run?: string; select?: (v: string) => void }) {
  const { value, error } = useApi<Record<string, string>>("/plugins")
  if (error) return <ErrorLine>{error}</ErrorLine>
  if (!value) return <Loading />
  return (
    <div className="tools">
      {run ? (
        <>
          <p>local filter adapters / sigma values preserved</p>
          {Object.entries(value)
            .filter(([, k]) => k === "filter-json")
            .map(([name]) => (
              <a
                key={name}
                className="outline"
                download
                href={apiRoot + "/plugins/" + name + "/rules/" + run}
              >
                [ download {name}.json ]
              </a>
            ))}
        </>
      ) : (
        <label>
          import adapter
          <select defaultValue="" onChange={(e) => select?.(e.target.value)}>
            <option value="">choose an adapter</option>
            {Object.entries(value)
              .filter(([, k]) => k === "delimited")
              .map(([name]) => (
                <option key={name}>{name}</option>
              ))}
          </select>
        </label>
      )}
    </div>
  )
}
