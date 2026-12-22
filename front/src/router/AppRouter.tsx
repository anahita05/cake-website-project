import { createBrowserRouter } from "react-router-dom";
import type { RouteObject } from "react-router-dom";
import RootLayout from "../layouts/RootLayout";
import CakesPage from "../pages/CakesPage";
import Home from "../pages/HomePage";
import ProductDetail from "../pages/ProductDetail";
import CartPage from "../pages/CartPage";
import ComingSoon from "../pages/ComingSoon";
import SignupPage from "../pages/SignupPage";
import LoginPage from "../pages/LoginPage";
import OrdersPage from "../pages/OrdersPage";
import ForgotPasswordPage from "../pages/ForgotPasswordPage";
import ResetPasswordPage from "../pages/ResetPasswordPage";
import SetPasswordPage from "../pages/SetPasswordPage";
import ProfilePage from "../pages/ProfilePage";
import RequireAuth from "../components/auth/RequireAuth";

const routes: RouteObject[] = [
  {
    path: "/",
    element: <RootLayout />,
    children: [
      { index: true, element: <Home /> },
      { path: "home", element: <Home /> },
      { path: "products/:slug", element: <ProductDetail /> },
      { path: "cart", element: <CartPage /> },
      {
        path: "orders",
        element: (
          <RequireAuth>
            <OrdersPage />
          </RequireAuth>
        ),
      },
      {
        path: "profile",
        element: (
          <RequireAuth>
            <ProfilePage />
          </RequireAuth>
        ),
      },
      {
        path: "set-password",
        element: (
          <RequireAuth>
            <SetPasswordPage />
          </RequireAuth>
        ),
      },
      { path: "cakes", element: <CakesPage /> },
      { path: "theme-cakes", element: <ComingSoon /> },
      { path: "desserts", element: <ComingSoon /> },
      { path: "forgot-password", element: <ForgotPasswordPage /> },
      { path: "reset-password", element: <ResetPasswordPage /> },
      { path: "signup", element: <SignupPage /> },
      { path: "login", element: <LoginPage /> },
      { path: "*", element: <ComingSoon /> },
    ],
  },
];

const router = createBrowserRouter(routes);

export default router;
