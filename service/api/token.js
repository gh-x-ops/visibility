import { getTokenResponse } from '@vercel/connect'
import { createRemoteJWKSet, jwtVerify } from 'jose'
import { AUDIENCE, ISSUER, createHandler } from '../lib/exchange.js'

const keys = createRemoteJWKSet(new URL(`${ISSUER}/.well-known/jwks`))

async function verify(token) {
  const { payload } = await jwtVerify(token, keys, { issuer: ISSUER, audience: AUDIENCE, algorithms: ['RS256'] })
  return payload
}

export const POST = createHandler({ verify, getTokenResponse, env: process.env })
