import { Client, cacheExchange, fetchExchange, subscriptionExchange } from "urql";
import { createClient as createWsClient } from "graphql-ws";

import { GRAPHQL_URL } from "./api";
import { DEMO } from "./demo/config";
import { demoExchange } from "./demo/exchange";

const httpUrl = GRAPHQL_URL;
const wsUrl = httpUrl.replace(/^http/, "ws");

export function makeClient(): Client {
  if (DEMO) {
    // The static demo answers from the recorded snapshot; nothing leaves the browser.
    return new Client({ url: "/graphql", exchanges: [demoExchange()], requestPolicy: "network-only" });
  }
  const exchanges = [cacheExchange, fetchExchange];
  if (typeof window !== "undefined") {
    const ws = createWsClient({ url: wsUrl });
    exchanges.push(
      subscriptionExchange({
        forwardSubscription(request) {
          const input = { ...request, query: request.query || "" };
          return {
            subscribe(sink) {
              const unsubscribe = ws.subscribe(input, sink);
              return { unsubscribe };
            },
          };
        },
      }),
    );
  }
  return new Client({ url: httpUrl, exchanges, requestPolicy: "cache-and-network" });
}
