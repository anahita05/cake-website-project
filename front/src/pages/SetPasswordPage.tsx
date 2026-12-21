import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { LuLock } from "react-icons/lu";
import AuthCard from "../components/login-register/AuthCard";
import InputField from "../components/login-register/InputField";
import { setPassword } from "../service/auth.service";
import { useAuthStore } from "../store/authStore";

const schema = z
  .object({
    currentPassword: z.string().optional(),
    newPassword: z
      .string()
      .min(8, "Password must be at least 8 characters")
      .max(128, "Password is too long"),
    confirmPassword: z.string().min(1, "Please confirm your password"),
  })
  .refine((d) => d.newPassword === d.confirmPassword, {
    message: "Passwords do not match",
    path: ["confirmPassword"],
  });

type FormValues = z.infer<typeof schema>;

export default function SetPasswordPage() {
  const navigate = useNavigate();
  const clearUser = useAuthStore((s) => s.clearUser);
  const [serverError, setServerError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [done, setDone] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      currentPassword: "",
      newPassword: "",
      confirmPassword: "",
    },
  });

  const onSubmit = async (data: FormValues) => {
    setIsLoading(true);
    setServerError(null);
    try {
      await setPassword({
        current_password: data.currentPassword || undefined,
        new_password: data.newPassword,
      });
      setDone(true);
      clearUser();
      setTimeout(() => navigate("/login"), 1200);
    } catch (err) {
      setServerError(
        err instanceof Error ? err.message : "Could not set password.",
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <AuthCard
      title="Set password"
      subtitle="Add or change your account password"
      panelProps={{
        icon: <LuLock className="w-7 h-7 text-white" />,
        title: (
          <>
            Secure your
            <br />
            account
          </>
        ),
        subtitle:
          "Set a password so you can also sign in with email. If you already have one, enter it as current password.",
        features: [
          "Works for Google accounts",
          "Signs you out everywhere after change",
          "Use a strong password",
        ],
      }}
    >
      {done ? (
        <div className="bg-green-50 border border-green-200 text-green-800 text-sm rounded-xl px-4 py-3">
          Password saved. Please sign in again...
        </div>
      ) : (
        <form
          onSubmit={handleSubmit(onSubmit)}
          noValidate
          className="flex flex-col gap-3.5"
        >
          {serverError && (
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl px-4 py-3"
            >
              {serverError}
            </div>
          )}
          <InputField
            id="currentPassword"
            label="Current password (if any)"
            type="password"
            showPasswordToggle
            placeholder="Leave blank if you don't have one"
            autoComplete="current-password"
            error={errors.currentPassword?.message}
            {...register("currentPassword")}
          />
          <InputField
            id="newPassword"
            label="New password"
            type="password"
            showPasswordToggle
            placeholder="Min. 8 characters"
            autoComplete="new-password"
            error={errors.newPassword?.message}
            {...register("newPassword")}
          />
          <InputField
            id="confirmPassword"
            label="Confirm new password"
            type="password"
            showPasswordToggle
            placeholder="Repeat your password"
            autoComplete="new-password"
            error={errors.confirmPassword?.message}
            {...register("confirmPassword")}
          />
          <button
            type="submit"
            disabled={isLoading}
            className="w-full h-10 rounded-xl text-sm font-semibold text-white bg-red-700 hover:bg-red-800 transition-all disabled:opacity-60 disabled:cursor-not-allowed flex items-center justify-center gap-2"
          >
            {isLoading ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                Saving...
              </>
            ) : (
              "Save password"
            )}
          </button>
        </form>
      )}
    </AuthCard>
  );
}
