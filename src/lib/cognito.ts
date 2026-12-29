import {
  confirmSignUp,
  fetchAuthSession,
  getCurrentUser,
  signIn,
  signOut,
  signUp,
} from "aws-amplify/auth";
import { Amplify } from "aws-amplify";

const region = import.meta.env.VITE_AWS_REGION;
const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID;
const userPoolClientId = import.meta.env.VITE_COGNITO_CLIENT_ID;

export const cognitoConfigured = Boolean(
  region && userPoolId && userPoolClientId &&
  ![region, userPoolId, userPoolClientId].some((value) => value.startsWith("REPLACE_")),
);

if (cognitoConfigured) {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId,
        userPoolClientId,
        loginWith: { email: true },
      },
    },
  });
}

export async function restoreAccessToken() {
  if (!cognitoConfigured) return null;
  try {
    await getCurrentUser();
    const session = await fetchAuthSession();
    return session.tokens?.accessToken.toString() ?? null;
  } catch {
    return null;
  }
}

export async function signInWithEmail(email: string, password: string) {
  const result = await signIn({ username: email.trim().toLowerCase(), password });
  return result.nextStep.signInStep;
}

export async function registerWithEmail(email: string, password: string) {
  const result = await signUp({
    username: email.trim().toLowerCase(),
    password,
    options: { userAttributes: { email: email.trim().toLowerCase() } },
  });
  return result.nextStep.signUpStep;
}

export async function confirmEmailRegistration(email: string, code: string) {
  const result = await confirmSignUp({ username: email.trim().toLowerCase(), confirmationCode: code.trim() });
  return result.isSignUpComplete;
}

export async function signOutUser() {
  await signOut();
}

export async function getAuthenticatedUserId() {
  if (!cognitoConfigured) return null;
  try {
    const user = await getCurrentUser();
    return user.userId || null;
  } catch {
    return null;
  }
}
