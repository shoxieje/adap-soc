import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"

import {
  type Body_login_login_access_token as AccessToken,
  LoginService,
  type UserPublic,
  type UserRegister,
  UsersService,
} from "@/client"
import { forgetAutoplay } from "@/components/Onboarding/autoplay"
import { belongsHere, HOME, TOKEN, WRONG_APP_MESSAGE } from "@/lib/role"
import { handleError } from "@/utils"
import useCustomToast from "./useCustomToast"

const isLoggedIn = () => {
  return localStorage.getItem(TOKEN) !== null
}

const useAuth = () => {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showErrorToast } = useCustomToast()

  const { data: user } = useQuery<UserPublic | null, Error>({
    queryKey: ["currentUser"],
    queryFn: async () => (await UsersService.readUserMe()).data,
    enabled: isLoggedIn(),
  })

  const login = async (data: AccessToken) => {
    const response = await LoginService.loginAccessToken({
      body: data,
    })
    localStorage.setItem(TOKEN, response.data.access_token)
    // Each host is one app (D-037): an account from the other app is logged straight out.
    const { data: user } = await UsersService.readUserMe()
    if (!belongsHere(user)) {
      localStorage.removeItem(TOKEN)
      throw new Error(WRONG_APP_MESSAGE)
    }
  }

  // Sign-up logs the applicant straight in: the next screen is home, where they start the camera
  // or, in the demo, pick a prepared applicant.
  const signUpMutation = useMutation({
    mutationFn: async (data: UserRegister) => {
      await UsersService.registerUser({ body: data })
      await login({ username: data.email, password: data.password })
    },
    onSuccess: () => {
      // Registration creates a fresh applicant with no application or bank account.
      queryClient.setQueryData(["myApplication"], null)
      queryClient.setQueryData(["myAccount"], null)
      queryClient.invalidateQueries({ queryKey: ["currentUser"] })
      return navigate({ to: "/home" })
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] })
    },
  })

  const loginMutation = useMutation({
    mutationFn: login,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["currentUser"] })
      navigate({ to: HOME })
    },
  })

  const logout = () => {
    localStorage.removeItem(TOKEN)
    forgetAutoplay()
    queryClient.clear()
    navigate({ to: "/login" })
  }

  return {
    signUpMutation,
    loginMutation,
    logout,
    user,
  }
}

export { isLoggedIn }
export default useAuth
